import { useEffect, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import './App.css'

// FIX for the JS initialization-order bug GPT reported:
// data is loaded FIRST, and the map is only created AFTER breaches
// are in state. The map never references a plotted variable before it exists.

const API_URL = '/api/breaches'
const ALL_TYPES = ['email', 'name', 'address', 'date of birth', 'phone', 'partial card', 'health care number', 'SIN']
const fmt = (n) => (n == null ? 'Unknown' : n.toLocaleString('en-CA'))
// Dot radius: log scale on affected count; null/unknown -> minimum size.
const radiusFor = (n) => (n == null ? 8 : Math.max(8, Math.min(42, 6 + Math.log10(n) * 8)))

function BreachCard({ b, onClose }) {
  if (!b) return null
  return (
    <aside className="card" aria-live="polite">
      <button className="close" onClick={onClose} aria-label="Close details">×</button>
      <h2>{b.company}</h2>
      <p><strong>Date:</strong> {b.date}</p>
      <p><strong>Location:</strong> {b.city}, {b.province} — Approximate location (HQ city centre)</p>
      <p><strong>Affected:</strong> {fmt(b.affected_count)}{b.affected_count_note ? ` — ${b.affected_count_note}` : ''}</p>
      <p><strong>What leaked:</strong> {b.data_types.join(', ')}</p>
      <p><strong>Source:</strong> <a href={b.source_url} target="_blank" rel="noreferrer">{b.source_name}</a></p>
    </aside>
  )
}

export default function App() {
  const mapEl = useRef(null)
  const mapRef = useRef(null)
  const markersRef = useRef([])
  const [breaches, setBreaches] = useState(null) // null = loading
  const [error, setError] = useState(null)
  const [selected, setSelected] = useState(null)
  const [typeFilter, setTypeFilter] = useState('all')
  const [maxDate, setMaxDate] = useState('2026-12')

  // Step 1 — load data first.
  useEffect(() => {
    fetch(API_URL)
      .then((r) => { if (!r.ok) throw new Error(`API returned ${r.status}`); return r.json() })
      .then((data) => { if (!Array.isArray(data)) throw new Error('API did not return a list'); setBreaches(data) })
      .catch((e) => setError(e.message))
  }, [])

  // Step 2 — only after breaches exist, create the map and plot them.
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

  // Step 3 — (re)plot markers only when data/filters change, after the map exists.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !breaches) return
    markersRef.current.forEach((m) => m.remove())
    markersRef.current = []
    const visible = breaches.filter((b) => {
      const okType = typeFilter === 'all' || b.data_types.includes(typeFilter)
      const okDate = b.date <= maxDate
      return okType && okDate && b.latitude != null && b.longitude != null
    })
    visible.forEach((b) => {
      const el = document.createElement('button')
      el.className = 'dot'
      el.title = `${b.company} — ${fmt(b.affected_count)} affected`
      el.style.width = el.style.height = `${radiusFor(b.affected_count) * 2}px`
      el.addEventListener('click', () => setSelected(b))
      markersRef.current.push(new maplibregl.Marker({ element: el }).setLngLat([b.longitude, b.latitude]).addTo(map))
    })
  }, [breaches, typeFilter, maxDate])

  const plotted = breaches?.filter((b) => b.latitude != null && b.longitude != null) ?? []
  const unplotted = breaches?.filter((b) => b.latitude == null || b.longitude == null) ?? []
  const filtered = breaches?.filter((b) => (typeFilter === 'all' || b.data_types.includes(typeFilter)) && b.date <= maxDate) ?? []

  return (
    <div className="app">
      <header>
        <h1>Canada Breach Map</h1>
        <p>Publicly reported Canadian breaches — real data only. Locations are HQ cities, marked approximate. This is a public-awareness map, not legal advice.</p>
      </header>
      <div className="controls">
        <label>Data type: <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
          <option value="all">All types</option>
          {ALL_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
        </select></label>
        <label>Up to: <input type="month" min="2017-01" max="2026-12" value={maxDate} onChange={(e) => setMaxDate(e.target.value)} /> <span>{maxDate}</span></label>
        <span className="count">{breaches ? `${filtered.length} of ${breaches.length} breaches shown` : 'Loading…'}</span>
      </div>
      {error && <div className="error" role="alert">Could not load breach data ({error}). The map shows an empty state rather than invented data. <button onClick={() => window.location.reload()}>Retry</button></div>}
      {breaches && breaches.length === 0 && <div className="empty">No breach records available yet — data loading / unavailable. No points are shown because none were supplied.</div>}
      {breaches && filtered.length === 0 && !error && <div className="empty">No breaches match the current filters. Try a later date or a different data type.</div>}
      <div className="map-wrap">
        <div ref={mapEl} className="map" aria-label="Map of Canadian breaches" />
        <BreachCard b={selected} onClose={() => setSelected(null)} />
      </div>
      <p className="legend">● Dot size = people affected (log scale). Minimum size = Unknown count. All pins: Approximate location (HQ city centre).</p>
      {unplotted.length > 0 && (
        <section className="unplotted">
          <h2>Records without a usable location</h2>
          <ul>{unplotted.map((b) => <li key={b.id}><button onClick={() => setSelected(b)}>{b.company}</button> — {b.date} — {fmt(b.affected_count)} affected</li>)}</ul>
        </section>
      )}
      <section className="list">
        <h2>All breaches in this prototype ({breaches?.length ?? '…'})</h2>
        <ul>{filtered.map((b) => <li key={b.id}><button onClick={() => setSelected(b)}>{b.company}</button> — {b.date}, {b.city}, {b.province} — {fmt(b.affected_count)} affected — {b.data_types.join(', ')}</li>)}</ul>
      </section>
      <footer>Sources: haveibeenpwned.com; Alberta government / news. Only the 5 approved real breaches are included. No simulated, mock or fabricated records.</footer>
    </div>
  )
}
