import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import maplibreWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import 'maplibre-gl/dist/maplibre-gl.css'
import './App.css'

// Bundle MapLibre's worker through Vite instead of relying on a runtime CDN/blob URL.
maplibregl.setWorkerUrl(maplibreWorker)

const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
const PAGE_SIZE = 200
const FILTERS = [
  { value: 'contact_address', label: 'Email addresses', groups: ['contact_address'] },
  { value: 'passwords', label: 'Passwords', groups: ['passwords'] },
  { value: 'payment_cards', label: 'Financial', groups: ['payment_cards'] },
  { value: 'government_id_sin', label: 'Government ID', groups: ['government_id_sin', 'date_of_birth'] },
  { value: 'health', label: 'Health', groups: ['health'] },
]
const fmt = (n) => (n == null ? 'Unknown' : Number(n).toLocaleString('en-CA'))
const radiusFor = (n) => (n == null ? 3 : Math.max(3, Math.min(8, 2 + Math.log10(Math.max(1, n)) * 1.4)))
const httpsUrl = (value) => {
  try { const url = new URL(value); return url.protocol === 'https:' ? url.href : null } catch { return null }
}
function inferFilterGroups(classes) {
  const groups = new Set()
  for (const value of classes || []) {
    const text = String(value).toLowerCase()
    if (/password|passcode|\bpin\b/.test(text)) groups.add('passwords')
    if (/social insurance|social security|\bsin\b|passport|driver|government.?issued|national id/.test(text)) groups.add('government_id_sin')
    if (/credit card|payment card|card number|bank account|partial card/.test(text)) groups.add('payment_cards')
    if (/health|medical|prescription/.test(text)) groups.add('health')
    if (/email|phone|address|contact/.test(text)) groups.add('contact_address')
    if (/date.?s? of birth|\bdob\b/.test(text)) groups.add('date_of_birth')
  }
  return [...groups]
}
function normalizeBreach(raw) {
  const date = raw.breach_date || raw.disclosed_date || ''
  return {
    id: String(raw.id ?? raw.slug ?? raw.dedupe_key ?? raw.company ?? ''),
    key: String(raw.slug || raw.id || ''),
    company: raw.org_name || raw.company || 'Unknown organisation',
    date, datePrecision: raw.date_precision || 'day',
    city: raw.hq_city || raw.city || 'Unknown city', province: raw.province || '',
    lon: raw.lon ?? raw.longitude ?? null, lat: raw.lat ?? raw.latitude ?? null,
    locationPrecision: raw.location_precision || raw.location_confidence || 'unknown',
    affectedCount: raw.affected_count ?? null, countLabel: raw.count_label || null,
    countIsEstimate: Boolean(raw.count_is_estimate), countNote: raw.count_note || raw.affected_count_note || '',
    dataClasses: Array.isArray(raw.data_classes) ? raw.data_classes : (Array.isArray(raw.data_types) ? raw.data_types : []),
    filterGroups: Array.isArray(raw.filter_groups) ? raw.filter_groups : inferFilterGroups(raw.data_classes || raw.data_types || []),
    statusLabel: raw.status_label || raw.status || 'Unknown status', sources: [],
  }
}
function dateWithinMonth(value, maxMonth) {
  if (!maxMonth || !value) return true
  const date = String(value)
  if (/^\d{4}$/.test(date)) return date <= maxMonth.slice(0, 4)
  return date.slice(0, 7) <= maxMonth
}
async function fetchJson(url) {
  let lastError
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(45000) })
      if (!response.ok) {
        const error = new Error(`Request failed (${response.status})`)
        error.status = response.status
        if (response.status >= 400 && response.status < 500) throw error
        throw error
      }
      return await response.json()
    } catch (error) {
      lastError = error
      if (error.status >= 400 && error.status < 500) break
      if (attempt < 2) await new Promise((resolve) => window.setTimeout(resolve, 800 * (attempt + 1)))
    }
  }
  throw lastError
}
async function fetchAllBreaches(onProgress) {
  const breaches = []
  let offset = 0
  let total = null
  do {
    const page = await fetchJson(`${API_BASE}/breaches?limit=${PAGE_SIZE}&offset=${offset}`)
    if (!Array.isArray(page.breaches) || !Number.isFinite(Number(page.total))) throw new Error('Unexpected paginated breach response')
    total = Number(page.total)
    breaches.push(...page.breaches)
    onProgress?.(`Loaded ${fmt(breaches.length)} of ${fmt(total)} records`)
    if (!page.breaches.length) break
    offset += page.breaches.length
  } while (offset < total)
  return breaches
}
async function loadBreachData(onProgress) {
  onProgress?.('Connecting to the breach API…')
  const recordsPromise = fetchAllBreaches(onProgress)
  const geojsonPromise = fetchJson(`${API_BASE}/breaches/geojson`)
  const [records, geojson] = await Promise.all([recordsPromise, geojsonPromise])
  if (geojson?.type !== 'FeatureCollection' || !Array.isArray(geojson.features)) throw new Error('Unexpected GeoJSON response')
  return { breaches: records.map(normalizeBreach), geojson, source: 'live' }
}
function DetailPanel({ breach, loading, onClose }) {
  const sources = (breach?.sources || []).map((s) => ({ ...s, safeUrl: httpsUrl(s.url) })).filter((s) => s.safeUrl)
  if (!breach) return null
  return <div className="detail-card">
    <button className="icon-button detail-close" onClick={onClose} aria-label="Close breach details">×</button>
    <span className="eyebrow">INCIDENT DETAILS</span>
    <h3>{breach.company}</h3>
    <dl>
      <div><dt>Date</dt><dd>{breach.date || 'Unknown'} {breach.datePrecision !== 'day' ? `(${breach.datePrecision} precision)` : ''}</dd></div>
      <div><dt>Location</dt><dd>{breach.city}{breach.province ? `, ${breach.province}` : ''}</dd></div>
      <div><dt>Affected</dt><dd>{breach.countLabel || fmt(breach.affectedCount)} {breach.countIsEstimate && <span className="estimate">Estimate</span>}</dd></div>
      <div><dt>Status</dt><dd>{breach.statusLabel}</dd></div>
      <div><dt>Data exposed</dt><dd>{breach.dataClasses.join(', ') || 'Not specified'}</dd></div>
    </dl>
    {breach.countNote && <p className="detail-note">{breach.countNote}</p>}
    <h4>Sources</h4>
    {loading ? <p className="muted">Loading source records…</p> : sources.length
      ? <ul className="source-list">{sources.map((s, i) => <li key={s.safeUrl + i}><a href={s.safeUrl} target="_blank" rel="noopener noreferrer">{s.label || s.provider || 'Source'} ↗</a></li>)}</ul>
      : <p className="muted">{breach.detailError || 'No individual source records are available.'}</p>}
  </div>
}
export default function App() {
  const mapEl = useRef(null)
  const mapRef = useRef(null)
  const markersRef = useRef([])
  const loadStartedRef = useRef(false)
  const [breaches, setBreaches] = useState(null)
  const [geojson, setGeojson] = useState(null)
  const [sourceMode, setSourceMode] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadProgress, setLoadProgress] = useState('Connecting to the breach API…')
  const [error, setError] = useState(null)
  const [selected, setSelected] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [typeFilter, setTypeFilter] = useState('all')
  const [maxDate, setMaxDate] = useState('')
  const openDetails = useCallback(async (breach) => {
    setSelected({ ...breach, sources: [] })
    if (sourceMode !== 'live' || !breach.key) return
    setDetailLoading(true)
    try {
      const detail = await fetchJson(`${API_BASE}/breaches/${encodeURIComponent(breach.key)}`)
      setSelected((current) => current?.id === breach.id ? { ...current, sources: Array.isArray(detail.sources) ? detail.sources : [] } : current)
    } catch (e) {
      setSelected((current) => current?.id === breach.id ? { ...current, detailError: e.message } : current)
    } finally { setDetailLoading(false) }
  }, [sourceMode])

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    setBreaches(null)
    setGeojson(null)
    setSourceMode(null)
    setLoadProgress('Connecting to the breach API…')
    try {
      const data = await loadBreachData(setLoadProgress)
      setBreaches(data.breaches)
      setGeojson(data.geojson)
      setSourceMode(data.source)
      setLoadProgress(`Loaded ${fmt(data.breaches.length)} records`)
    } catch (e) {
      setError(e.name === 'TimeoutError' ? 'The breach API took longer than 45 seconds to respond. Please retry.' : e.message || 'The breach API could not be reached.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (loadStartedRef.current) return
    loadStartedRef.current = true
    loadData()
  }, [loadData])

  // Mount MapLibre as soon as the fixed-size canvas exists, independently of API timing.
  useEffect(() => {
    if (!mapEl.current || mapRef.current) return
    const map = new maplibregl.Map({
      container: mapEl.current,
      style: { version: 8, sources: { osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, attribution: '© OpenStreetMap contributors' } }, layers: [{ id: 'osm', type: 'raster', source: 'osm' }] },
      center: [-96.5, 56.5], zoom: 3.2, minZoom: 2, maxZoom: 12,
    })
    mapRef.current = map
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    map.once('load', () => map.resize())
    const resizeObserver = new ResizeObserver(() => map.resize())
    resizeObserver.observe(mapEl.current)
    return () => { resizeObserver.disconnect(); map.remove(); mapRef.current = null; markersRef.current = [] }
  }, [])

  const filtered = useMemo(() => breaches?.filter((b) =>
    (typeFilter === 'all' || FILTERS.find((f) => f.value === typeFilter)?.groups.some((g) => b.filterGroups.includes(g))) &&
    dateWithinMonth(b.date, maxDate)
  ) ?? [], [breaches, typeFilter, maxDate])
  const filteredIds = useMemo(() => new Set(filtered.map((b) => b.id)), [filtered])
  const plotted = useMemo(() => (geojson?.features || []).filter((feature) => {
    const props = feature.properties || {}
    const id = String(props.id ?? props.slug ?? '')
    return filteredIds.has(id) || filtered.some((b) => b.key && b.key === String(props.slug || ''))
  }), [geojson, filteredIds, filtered])
  const unplotted = filtered.filter((b) => b.lon == null || b.lat == null)
  const mappedCount = filtered.filter((b) => b.lon != null && b.lat != null).length

  useEffect(() => {
    const map = mapRef.current
    if (!map || !geojson) return
    const drawMarkers = () => {
      markersRef.current.forEach((marker) => marker.remove())
      markersRef.current = []
      const bounds = new maplibregl.LngLatBounds()
      plotted.forEach((feature) => {
        const props = feature.properties || {}
        const id = String(props.id ?? props.slug ?? '')
        const breach = filtered.find((item) => item.id === id || (item.key && item.key === String(props.slug || '')))
        if (!breach) return
        const coordinates = feature.geometry?.coordinates
        if (!Array.isArray(coordinates) || coordinates.length < 2) return
        const [lon, lat] = coordinates.map(Number)
        if (!Number.isFinite(lon) || !Number.isFinite(lat)) return
        const el = document.createElement('button')
        const approximate = ['approximate', 'hq_city_approximate'].includes(breach.locationPrecision)
        el.className = `map-marker ${approximate ? 'is-approximate' : 'is-verified'}`
        el.style.width = el.style.height = `${radiusFor(breach.affectedCount) * 2}px`
        el.title = `${breach.company} — ${breach.countLabel || fmt(breach.affectedCount)} affected`
        el.setAttribute('aria-label', `Show ${breach.company} details`)
        el.addEventListener('click', () => openDetails(breach))
        markersRef.current.push(new maplibregl.Marker({ element: el, anchor: 'center' }).setLngLat([lon, lat]).addTo(map))
        bounds.extend([lon, lat])
      })
      if (!bounds.isEmpty()) map.fitBounds(bounds, { padding: 70, maxZoom: 5.2, duration: 450 })
      else map.jumpTo({ center: [-96.5, 56.5], zoom: 3.2 })
    }
    if (map.loaded()) drawMarkers()
    else map.once('load', drawMarkers)
  }, [geojson, plotted, filtered, openDetails])

  return <div className="app-shell">
    <header className="topbar">
      <div className="brand">
        <div className="brand-mark" aria-hidden="true">CB</div>
        <div><div className="brand-name">Canada Breach Map</div><div className="brand-descriptor">A public-interest view of reported data breaches</div></div>
      </div>
      <div className="topbar-note">DATA PROVENANCE FIRST</div>
    </header>
    <main className="dashboard">
      <section className="intro">
        <div className="eyebrow">CANADIAN CYBER INCIDENTS</div>
        <h1>Explore reported data breaches</h1>
        <p>Filter verified reports by date and exposed data type. Every plotted location is labelled by confidence.</p>
      </section>

      <section className="metrics" aria-label="Incident metrics">
        <article className="metric-card"><div className="metric-label">REPORTED INCIDENTS</div><div className="metric-value">{breaches ? fmt(filtered.length) : loading ? '…' : '—'}</div><div className="metric-note">{breaches ? 'Matching current filters' : loading ? 'Loading complete dataset' : 'Dataset unavailable'}</div></article>
        <article className="metric-card"><div className="metric-label">MAPPED INCIDENTS</div><div className="metric-value">{breaches ? fmt(mappedCount) : loading ? '…' : '—'}</div><div className="metric-note">Verified or approximate coordinates</div></article>
        <article className="metric-card"><div className="metric-label">LOCATION UNKNOWN</div><div className="metric-value">{breaches ? fmt(unplotted.length) : loading ? '…' : '—'}</div><div className="metric-note">Shown in the list, never plotted</div></article>
      </section>

      <section className="filter-toolbar" aria-label="Breach filters">
        <div className="filter-heading">FILTERS</div>
        <div className="filter-controls">
          <label className="date-filter"><span>Date range</span><div className="date-input-wrap"><span>{maxDate || "All available dates"}</span><input type="month" min="2014-01" max="2026-12" value={maxDate} onChange={(e) => setMaxDate(e.target.value)} aria-label="Show breaches up to month"/></div></label>
          <div className="type-filters"><span className="filter-caption">Data exposed</span><div className="chip-row">
            {FILTERS.map((filter) => <button key={filter.value} type="button" aria-pressed={typeFilter === filter.value} className={`filter-chip ${typeFilter === filter.value ? 'active' : ''}`} onClick={() => setTypeFilter(typeFilter === filter.value ? 'all' : filter.value)}>{filter.label}</button>)}
          </div></div>
          <div className="filter-note">Filters reflect API filter_groups values</div>
        </div>
      </section>

      {loading && <div className="status-banner is-loading" role="status" aria-live="polite"><span className="loading-spinner" aria-hidden="true"/>{loadProgress}. Large datasets can take a little while; this page will keep waiting for the complete result.</div>}
      {error && <div className="status-banner is-error" role="alert">Could not load the complete breach dataset: {error}. No partial or bundled records are being substituted. <button onClick={loadData}>Retry loading</button></div>}

      <section className="content-grid">
        <article className="panel map-panel">
          <div className="panel-heading"><div><h2>Incident map</h2><p>OpenStreetMap basemap · real backend records only</p></div></div>
          <div className="map-stage">
            <div ref={mapEl} className="map-canvas" aria-label="Map of Canadian breach locations"/>
            {breaches && !loading && plotted.length === 0 && <div className="map-empty"><strong>No breach locations to display</strong><span>Incident markers will appear when the API returns records with usable coordinates.<br/>Unknown locations are never plotted.</span></div>}
            <div className="map-legend"><span><i className="legend-dot verified"/>Verified location</span><span><i className="legend-dot approximate"/>Approximate location</span></div>
          </div>
        </article>

        <aside className="panel side-panel">
          <div className="panel-heading"><div><h2>{selected ? 'Breach details' : 'Location unavailable'}</h2><p>{selected ? 'Source-backed incident information.' : 'Records with unknown coordinates stay visible here.'}</p></div></div>
          {selected ? <DetailPanel breach={selected} loading={detailLoading} onClose={() => setSelected(null)}/> :
            <div className="unknown-card">
              {unplotted.length ? <><div className="unknown-count">{fmt(unplotted.length)} records</div><ul className="unknown-list">{unplotted.slice(0, 30).map((b) => <li key={b.id}><button onClick={() => openDetails(b)}>{b.company}</button><span>{b.date || 'Unknown date'} · {b.countLabel || fmt(b.affectedCount)} affected</span></li>)}</ul>{unplotted.length > 30 && <p className="muted">Showing 30 of {fmt(unplotted.length)} records.</p>}</> :
                <div className="unknown-empty"><strong>No unlocated records</strong><span>Incidents with location_confidence = unknown will be listed here instead of appearing on the map.</span></div>}
            </div>}
        </aside>
      </section>

      <footer className="timeline">
        <div className="timeline-label">TIMELINE</div>
        <div className="timeline-status">{breaches ? `${fmt(filtered.length)} records through ${maxDate || 'all available dates'} · Live API data` : loading ? loadProgress : 'Timeline unavailable until the API request succeeds.'}</div>
      </footer>
      <p className="data-footnote">Source links are retrieved from individual breach detail records and restricted to HTTPS. Estimate labels and date precision are preserved from the API.</p>
    </main>
  </div>
}
