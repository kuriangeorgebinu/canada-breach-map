# Canada Breach Map – backend (prototype v0.2.7)

FastAPI + PostgreSQL/PostGIS API that polls real breach sources daily (Have I Been Pwned, Ransomware.live, RansomFeed, Who Lost My Data?)
and serves Canadian breaches as JSON and GeoJSON for the map. Real data only: a feed that's down is shown as
unavailable, never filled in.

Run locally on Kurian's PC (no Docker): double-click `start_backend.bat`, then open http://127.0.0.1:8000/docs
(needs PostgreSQL 16 + PostGIS with the local `cbm` database). With Docker instead: `docker compose up --build`.
Design, sources, seed citations and open items: see DESIGN.md
