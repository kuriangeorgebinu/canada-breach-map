# Canada Breach Map – backend (prototype v0.2)

FastAPI + PostgreSQL/PostGIS API that polls real breach sources daily (Have I Been Pwned, Ransomware.live, RansomFeed, Who Lost My Data?)
and serves Canadian breaches as JSON and GeoJSON for the map. Real data only: a feed that's down is shown as
unavailable, never filled in.

Run locally on Kurian's PC: `docker compose up --build` then open http://localhost:8000/docs
Design, sources, seed citations and open items: see DESIGN.md
