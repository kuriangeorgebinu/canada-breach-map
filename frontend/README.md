# Canada Breach Map — frontend integration

React 19 + Vite + MapLibre GL JS frontend integrated with the Canada Breach Map FastAPI backend.

## Run locally

```bash
cd frontend/app
npm install
npm run dev
npm run build
```

The app expects the backend at `http://127.0.0.1:8000` by default. Override it with `VITE_API_BASE_URL`, for example:

```bash
VITE_API_BASE_URL=https://api.example.ca npm run dev
```

The backend must allow the frontend origin through its CORS configuration. The backend code currently configures `CORS_ORIGINS`; `http://localhost:5173` should be included for Vite development.

## API contract used

- `GET /breaches` — reads the `{ total, count, breaches }` response envelope.
- `GET /breaches/geojson` — reads a GeoJSON `FeatureCollection`; point coordinates are `[longitude, latitude]`.
- `GET /breaches/{id-or-slug}` — fetched when a record is opened; individual `sources[]` entries provide the source URLs and labels.

The frontend maps the backend projection (`org_name`, `breach_date` / `disclosed_date`, `hq_city`, `province`, `lon`, `lat`, `location_precision`, `data_classes`, `count_label`, `count_is_estimate`, `count_note`, `status_label`, and `date_precision`) into its display model. Source links are rendered only when their URL protocol is HTTPS.

## Fallback behaviour

`app/public/api/breaches.json` is used only when the API request fails at the network level (backend unreachable). HTTP errors and malformed API responses remain visible errors; they do not silently switch the user to stale fallback data. The fallback file is a static prototype dataset and does not contain individual source records, so its detail panel explicitly reports that no individual source records are available.

## Filtering and estimates

The month control is inclusive through the selected month. Date comparisons use the backend date string and preserve year/month precision instead of inventing a day. `count_is_estimate` is surfaced as an Estimate label, and `count_note` is displayed with the count (including the Alberta approximately 350,000 estimate and its qualification).

## Verification notes

This source package was prepared from the repository's `main` branch. It has not been deployed. A live backend at `localhost:8000` was not available in this environment; do not treat live API testing as passed. Run `npm run build` in `frontend/app` after installing dependencies to verify the build in the target environment.
