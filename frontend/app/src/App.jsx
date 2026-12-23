import { useEffect, useMemo, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import './App.css'

const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
const FALLBACK_URL = '/api/breaches.json'
const DATA_TYPE_FILTERS = [
  { value: 'passwords', label: 'Passwords' },
  { value: 'government_id_sin', label: 'Government ID / SIN' },
  { value: 'payment_cards', label: 'Payment cards' },
  { value: 'health', label: 'Health information' },
  { value: 'contact_address', label: 'Contact details' },
  { value: 'date_of_birth', label: 'Date of birth' },
]
const PAGE_SIZE = 200
const fmt = (n) => (n == null ? 'Unknown' : Number(n).toLocaleString('en-CA'))
const radiusFor = (n) => (n == null ? 8 : Math.max(8, Math.min(42, 6 + Math.log10(Math.max(1, n)) * 8)))
const httpsUrl = (value) => {
  try {
    const url = new URL(value)
    return url.protocol === 'https:' ? url.href : null
  } catch {
    return null
  }
}

function inferFilterGroups(dataClasses) {
  const groups = new Set()
  for (const value of dataClasses || []) {
    const text = String(value).toLowerCase()
    if (/password|passcode|\bpin\b/.test(text)) groups.add('passwords')
    if (/social insurance|social security|\bsin\b|passport|driver|government.?issued|national id/.test(text)) groups.add('government_id_sin')
    if (/credit card|payment card|card number|bank account|partial card/.test(text)) groups.add('payment_cards')
    if (/health|medical|prescription|health care/.test(text)) groups.add('health')
    if (/email|phone|address|contact/.test(text)) groups.add('contact_address')
    if (/date.?s? of birth|\bdob\b/.test(text)) groups.add('date_of_birth')
  }
  return [...groups]
}

function normalizeBreach(raw) {
  // Live API projection (app/db.py SELECT_BREACH) -> stable view model.
  const date = raw.breach_date || raw.disclosed_date || ''
  return {
    id: String(raw.id ?? raw.slug ?? raw.dedupe_key ?? raw.company ?? ''),
    key: String(raw.slug || raw.id || ''),
    company: raw.org_name || raw.company || 'Unknown organisation',
    date,
    datePrecision: raw.date_precision || 'day',
    city: raw.hq_city || raw.city || 'Unknown city',
    province: raw.province || '',
    lon: raw.lon ?? raw.longitude ?? null,
    lat: raw.lat ?? raw.latitude ?? null,
    locationPrecision: raw.location_precision || raw.location_confidence || 'unknown',
    affectedCount: raw.affected_count ?? null,
    countLabel: raw.count_label || null,
    countIsEstimate: Boolean(raw.count_is_estimate),
    countNote: raw.count_note || raw.affected_count_note || '',
    dataClasses: Array.isArray(raw.data_classes) ? raw.data_classes : (Array.isArray(raw.data_types) ? raw.data_types : []),
    filterGroups: Array.isArray(raw.filter_groups) ? raw.filter_groups : inferFilterGroups(raw.data_classes || raw.data_types || []),
    statusLabel: raw.status_label || raw.status || 'Unknown status',
    raw,
    sources: [],
  }
}

function dateWithinMonth(dateValue, maxMonth) {
  if (!maxMonth || !dateValue) return true
  // Compare YYYY-MM prefixes. This correctly includes all dates in the selected month,
  // and handles year-precision records (YYYY) without inventing a day or month.
  const value = String(dateValue).slice(0, 7)
  if (/^\d{4}$/.test(String(dateValue))) return String(dateValue) <= maxMonth.slice(0, 4)
  return /^\d{4}-\d{2}$/.test(value) ? value <= maxMonth : true
}

async function fetchJson(url) {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`Request ${url} returned ${response.status}`)
  return response.json()
}

async function fetchAllBreaches() {
  const breaches = []
  let offset = 0
  let total = null

  do {
    const page = await fetchJson(`${API_BASE}/breaches?limit=${PAGE_SIZE}&offset=${offset}`)
    if (!Array.isArray(page.breaches) || !Number.isFinite(Number(page.total))) {
      throw new Error('Backend returned an unexpected paginated breach response')
    }
    total = Number(page.total)
    breaches.push(...page.breaches)
    if (page.breaches.length === 0) break
    offset += page.breaches.length
  } while (offset < total)

  return breaches
}

async function loadBreachData() {
  try {
    // A successful response from either endpoint means the backend is reachable.
    // HTTP/API errors are not treated as an outage and must not silently show stale fallback data.
    const [allBreaches, geojson] = await Promise.all([
      fetchAllBreaches(),
      fetchJson(`${API_BASE}/breaches/geojson`),
    ])
    if (geojson?.type !== 'FeatureCollection' || !Array.isArray(geojson.features)) {
      throw new Error('Backend returned an unexpected GeoJSON response shape')
    }
    return { breaches: allBreaches.map(normalizeBreach), geojson, source: 'live' }
  } catch (error) {
    // Only a network-level failure (backend unreachable) permits local fallback.
    if (!(error instanceof TypeError)) throw error
    const fallback = await fetchJson(FALLBACK_URL)
    if (!Array.isArray(fallback)) throw new Error('Local fallback file is not a breach list')
    const breaches = fallback.map(normalizeBreach)
    const features = breaches.filter((b) => b.lon != null && b.lat != null).map((b) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [Number(b.lon), Number(b.lat)] },
      properties: { id: b.id, slug: b.key, org_name: b.company },
    }))
    return { breaches, geojson: { type: 'FeatureCollection', features }, source: 'fallback' }
  }
}

function BreachCard({ breach, loading, onClose }) {
  if (!breach) return null
  const sources = (breach.sources || []).map((source) => ({ ...source, safeUrl: httpsUrl(source.url) })).filter((s) => s.safeUrl)
  return (
    <aside className="card" aria-live="polite">
      <button className="close" onClick={onClose} aria-label="Close details">×</button>
      <h2>{breach.company}</h2>
      <p><strong>Date:</strong> {breach.date || 'Unknown'} {breach.datePrecision !== 'day' ? `(${breach.datePrecision} precision)` : ''}</p>
      <p><strong>Location:</strong> {breach.city}{breach.province ? `, ${breach.province}` : ''} — {breach.locationPrecision === 'hq_city_approximate' || breach.locationPrecision === 'approximate' ? 'Approximate HQ location' : 'Location precision not specified'}</p>
      <p><strong>Affected:</strong> {breach.countLabel || fmt(breach.affectedCount)} {breach.countIsEstimate && <strong className="estimate">Estimate</strong>}</p>
      {breach.countNote && <p>{breach.countNote}</p>}
      <p><strong>Status:</strong> {breach.statusLabel}</p>
      <p><strong>What leaked:</strong> {breach.dataClasses.length ? breach.dataClasses.join(', ') : 'Not specified'}</p>
      <p><strong>Sources:</strong></p>
      {loading && <p>Loading source records…</p>}
      {!loading && sources.length > 0 && <ul>{sources.map((source, index) => <li key={`${source.url}-${index}`}><a href={source.safeUrl} target="_blank" rel="noopener noreferrer">{source.label || source.provider || 'Source'}</a></li>)}</ul>}
      {!loading && breach.detailError && <p className="error">Could not load source records: {breach.detailError}</p>}
      {!loading && sources.length === 0 && !breach.detailError && <p>No individual source records are available for this record.</p>}
    </aside>
  )
}

export default function App() {
  const mapEl = useRef(null)
  const mapRef = useRef(null)
  const markersRef = useRef([])
  const [breaches, setBreaches] = useState(null)
  const [geojson, setGeojson] = useState(null)
  const [sourceMode, setSourceMode] = useState(null)
  const [error, setError] = useState(null)
  const [selected, setSelected] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [typeFilter, setTypeFilter] = useState('all')
  const [maxDate, setMaxDate] = useState('2026-12')

  useEffect(() => {
    let cancelled = false
    loadBreachData()
      .then((data) => {
        if (cancelled) return
        setBreaches(data.breaches)
        setGeojson(data.geojson)
        setSourceMode(data.source)
      })
      .catch((e) => { if (!cancelled) setError(e.message) })
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    if (!breaches || !mapEl.current || mapRef.current) return
    const map = new maplibregl.Map({
      container: mapEl.current,
      style: { version: 8, sources: { osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, attribution: '© OpenStreetMap contributors' } }, layers: [{ id: 'osm', type: 'raster', source: 'osm' }] },
      center: [-96.5, 56.5],
      zoom: 3.2,
    })
    mapRef.current = map
    map.addControl(new maplibregl.NavigationControl(), 'top-right')
    return () => { map.remove(); mapRef.current = null }
  }, [breaches])

  const filtered = useMemo(() => breaches?.filter((b) =>
    (typeFilter === 'all' || b.filterGroups.includes(typeFilter)) && dateWithinMonth(b.date, maxDate)
  ) ?? [], [breaches, typeFilter, maxDate])
  const filteredIds = useMemo(() => new Set(filtered.map((b) => b.id)), [filtered])
  const plotted = useMemo(() => (geojson?.features || []).filter((feature) => {
    const props = feature.properties || {}
    const id = String(props.id ?? props.slug ?? '')
    return filteredIds.has(id) || filtered.some((b) => b.key && b.key === String(props.slug || ''))
  }), [geojson, filteredIds, filtered])
  const unplotted = filtered.filter((b) => b.lon == null || b.lat == null)

  useEffect(() => {
    const map = mapRef.current
    if (!map || !geojson) return
    markersRef.current.forEach((marker) => marker.remove())
    markersRef.current = []
    plotted.forEach((feature) => {
      const props = feature.properties || {}
      const id = String(props.id ?? props.slug ?? '')
      const breach = filtered.find((item) => item.id === id || (item.key && item.key === String(props.slug || '')))
      if (!breach) return
      const [lon, lat] = feature.geometry.coordinates
      if (!Number.isFinite(lon) || !Number.isFinite(lat)) return
      const el = document.createElement('button')
      el.className = 'dot'
      el.title = `${breach.company} — ${breach.countLabel || fmt(breach.affectedCount)} affected`
      el.style.width = el.style.height = `${radiusFor(breach.affectedCount) * 2}px`
      el.setAttribute('aria-label', `Show ${breach.company} details`)
      el.addEventListener('click', () => openDetails(breach))
      markersRef.current.push(new maplibregl.Marker({ element: el }).setLngLat([lon, lat]).addTo(map))
    })
  // openDetails is intentionally stable within the render; the effect is re-run on filters/data.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [geojson, plotted, filtered])

  async function openDetails(breach) {
    setSelected({ ...breach, sources: [] })
    if (sourceMode !== 'live' || !breach.key) return
    setDetailLoading(true)
    try {
      const detail = await fetchJson(`${API_BASE}/breaches/${encodeURIComponent(breach.key)}`)
      setSelected((current) => current?.id === breach.id ? { ...current, sources: Array.isArray(detail.sources) ? detail.sources : [] } : current)
    } catch (e) {
      setSelected((current) => current?.id === breach.id ? { ...current, detailError: e.message } : current)
    } finally {
      setDetailLoading(false)
    }
  }

  return (
    <div className="app">
      <header>
        <h1>Canada Breach Map</h1>
        <p>Publicly reported Canadian breaches — real data only. Locations are HQ cities, marked approximate where specified. This is a public-awareness map, not legal advice.</p>
      </header>
      <div className="controls">
        <label>Data type: <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
          <option value="all">All types</option>
          {DATA_TYPE_FILTERS.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}
        </select></label>
        <label>Up to: <input type="month" min="2017-01" max="2026-12" value={maxDate} onChange={(e) => setMaxDate(e.target.value)} /> <span>{maxDate || 'All dates'}</span></label>
        <span className="count">{breaches ? `${filtered.length} of ${breaches.length} breaches shown` : 'Loading…'}</span>
      </div>
      {sourceMode === 'fallback' && <div className="empty" role="status">Backend is unreachable. Showing the bundled prototype dataset; live details and source records are unavailable.</div>}
      {error && <div className="error" role="alert">Could not load breach data ({error}). The local fallback is used only when the backend cannot be reached. <button onClick={() => window.location.reload()}>Retry</button></div>}
      {breaches && breaches.length === 0 && <div className="empty">No breach records available yet — no points are shown because none were supplied.</div>}
      {breaches && filtered.length === 0 && !error && <div className="empty">No breaches match the current filters. Try a later date or a different data type.</div>}
      <div className="map-wrap">
        <div ref={mapEl} className="map" aria-label="Map of Canadian breaches" />
        <BreachCard breach={selected} loading={detailLoading} onClose={() => setSelected(null)} />
      </div>
      <p className="legend">● Dot size = affected count (log scale). Unknown counts use the minimum size. Map points come from the backend GeoJSON coordinates [longitude, latitude].</p>
      {unplotted.length > 0 && <section className="unplotted"><h2>Records without a usable location</h2><ul>{unplotted.map((b) => <li key={b.id}><button onClick={() => openDetails(b)}>{b.company}</button> — {b.date || 'Unknown date'} — {b.countLabel || fmt(b.affectedCount)} affected</li>)}</ul></section>}
      <section className="list">
        <h2>All breaches ({filtered.length} matching records)</h2>
        <ul>{filtered.map((b) => <li key={b.id}><button onClick={() => openDetails(b)}>{b.company}</button> — {b.date || 'Unknown date'}, {b.city}{b.province ? `, ${b.province}` : ''} — {b.countLabel || fmt(b.affectedCount)} affected{b.countIsEstimate ? ' (estimate)' : ''} — {b.dataClasses.join(', ') || 'Data classes unspecified'}</li>)}</ul>
      </section>
      <footer>Source links are loaded from each breach's individual backend detail record and restricted to HTTPS. Count estimates are labelled as estimates; dates respect the precision supplied by the backend. {sourceMode === 'fallback' ? 'Bundled fallback data is shown because the API could not be reached.' : 'Live data supplied by the Canada Breach Map API.'}</footer>
    </div>
  )
}
