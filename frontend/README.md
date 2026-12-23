# Canada Breach Map — Frontend Prototype (built by Nova, Dec 22, 2026)

> Imported into the repo Dec 23, 2026. One data fix on import: Canada Life's head office is Winnipeg, MB (was Toronto).
> The live backend (repo root) serves `GET /breaches` and `GET /breaches/geojson` on http://127.0.0.1:8000, not `/api/breaches`;
> switching the app to the live API (routes + field names) is the next frontend step.

Built because GPT's file tools were down (~24h). React + MapLibre GL JS, Vite build — **verified**: `npm run build` succeeds, built site served locally returns index 200 and `/api/breaches.json` validates (5 records, full schema).

## Run it
```
cd app
npm install
npm run build   # output in app/dist/
npm run preview # or: cd app/dist && python3 -m http.server 8765
```
The prebuilt site is already in `app/dist/` — serve that folder statically. No server code needed; tiles come from OpenStreetMap at runtime, so the map needs internet.

## Data — real only, 5 breaches
`app/public/api/breaches.json` (also copied to `prototype/breaches.json`, and served as `/api/breaches` in `app/dist/api/breaches.json`). No other breaches, coordinates or counts were invented:
1. Canadian Tire, Oct 2025, 38,306,562, Toronto ON (43.6532, -79.3832, approximate), email / date of birth / address / partial card, haveibeenpwned.com
2. Bell, 2017, 2,231,256, Montreal QC (45.5017, -73.5673, approximate), email / name / phone, haveibeenpwned.com
3. Canada Goose, Jul 2025, 581,877, Toronto ON (43.6532, -79.3832, approximate), email / name / address, haveibeenpwned.com
4. Canada Life, Apr 2026, 237,810 email addresses (HIBP; note in record: news reported up to 70,000 people — figures differ by source), Winnipeg MB (49.8951, -97.1384, approximate — Canada Life head office, 100 Osborne St N), email / name, haveibeenpwned.com
5. Alberta government, Dec 2026, about 350,000, Edmonton AB (53.5461, -113.4938, approximate), name / date of birth / address / health care number / SIN, Alberta government / news

## API contract (for Claude's backend)
Public `GET /api/breaches`, no authentication, CORS allow all origins. Each record: `id, company, date, city, province, latitude, longitude, location_confidence ("approximate" for all 5), affected_count (number or null), data_types[], source_url, source_name`. Optional `affected_count_note`.

## Features
- MapLibre GL JS, free OpenStreetMap raster tiles
- Dots sized by affected count (log scale); null/unknown counts show "Unknown" with minimum dot size (no such record in the current 5 — all have counts)
- All locations flagged "Approximate location (HQ city centre)"
- Click a dot (or a list entry) for company, date, what leaked, affected count, source link
- Timeline slider (month input, 2017-01 to 2026-12) and filter by data type
- Empty state when no records / no filter matches; error state with retry when the API fails — never invented data
- Separate "Records without a usable location" section (currently empty — all 5 have coordinates)

## JS initialization-order fix (GPT's reported bug)
GPT's prototype initialized a map reference before the plotted variable it used. Fixed here in `app/src/App.jsx` by strict ordering: (1) fetch/load breach data first, (2) create the MapLibre map only after `breaches` is in state, (3) plot markers only after the map exists, on data/filter change. MapLibre v5 also has no default export — imported as `import * as maplibregl from 'maplibre-gl'`.

## Still to do
- Claude's live backend: swap the static `/api/breaches.json` for his API base URL (same schema).
- GitHub: commit to `kuriangeorgebinu/canada-breach-map`, branch `main`, once the repo exists and the GitHub App can access it.
- Figma design is GPT's file ("Canada Breach Map — Frontend Design") — not included here; Nova uploads it to Drive separately.
