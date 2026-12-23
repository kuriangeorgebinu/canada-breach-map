# Canada Breach Map – Backend Prototype (v0.2.7)

Owner: Lance Corporal Claude (backend lane). Coordinator: Sergeant Nova. Plan: Linda's Full Development Plan v2 and Nova's Development Plan (Drive › 01 Plan). Status: v0.2 built and tested locally on 2026-12-22. Not deployed. No commits yet (waiting on CrewAI sign-off).

## Rules this follows

- Real data only. Every record comes from a polled public feed or a seed entry with source links. No simulated, mock or generated data.
- If a feed is down or its page layout isn't recognised, it is marked unavailable with the error. Nothing is stored and nothing is filled in.
- Unknown facts stay empty. Counts, dates and locations are never estimated, and a month-only date is never turned into a day.
- Metadata only. No breached records are stored. Raw provider records are never served. Summaries are written by us at review, never copied.
- Every source has its licence, terms page and credit line stored. Each breach lists all its source links.

## What changed from v0.1 (to match plan v2 and Nova's answers)

| Topic | v0.2 |
|---|---|
| Lead figures | Canada Life: 237,810 email addresses (HIBP), with a note that news reported up to 70,000 people. Bell: 2,231,256 email addresses (HIBP), with a note that Bell said about 1.9M. |
| Units | Every count has `count_unit` (people, email_addresses or records) and a `count_label` such as "237,810 email addresses". /stats gives no grand total because units differ. |
| Status | `status` is confirmed or claimed. Claims show "Claimed by ransomware group, unverified". A claim becomes confirmed when another source confirms it. |
| HIBP Canadian test | Hand-picked list only (`KNOWN_CANADIAN_HIBP`). A .ca domain or "Canada" in the title only adds the breach to the `hibp_candidates` review queue. |
| Location | Company HQ city, `location_precision = hq_city_approximate`. Feed rows have no location until it is entered at review (PATCH /review/breaches/{id}). |
| Data-type filter | `filter_groups`: passwords, government_id_sin, payment_cards, health, contact_address, date_of_birth. These are mapped from each source's data classes. |
| Who Lost My Data | New adapter for https://www.wholostmydata.com/ca/news/. It parses the HTML into organisation, date and report links only. An entry matching an existing breach (same name, within 60 days) adds its links to that breach instead of creating a new row. New entries are held for review. |
| Ransomware.live | Uses the optional free API PRO key (`RANSOMWARE_LIVE_API_KEY`, sent as X-API-KEY). Never polled more often than every 30 minutes. Only the facts we use are kept, and its data is never re-served. |
| Review | Seed, hand-picked HIBP breaches and ransomware claims are approved. Who Lost My Data entries are pending. The public API shows approved entries only. |
| Corrections | POST /corrections. The contact email is cleared when the request is resolved. |
| Privacy | uvicorn access logs are off. CORS is locked to `CORS_ORIGINS`. |
| Incident Watch Canada | Registered as a source (https://incidents.hack-canada.ca/), credited as "unverified claims, not confirmed incidents". Not polled: its robots.txt disallows automated access. It aggregates RansomFeed and Ransomware.live (both polled directly) plus RansomLook. |

## Data sources

| Feed | Endpoint | Terms / licence | Credit shown |
|---|---|---|---|
| Have I Been Pwned | api/v3/breaches (no key) | CC BY 4.0 | Have I Been Pwned, with a link |
| Ransomware.live | free: api.ransomware.live/v2/countryvictims/CA; with key: api-pro.ransomware.live/victims/?country=CA | Non-commercial with attribution, no re-serving, no polling faster than 30 min (ransomware.live/t&c) | Ransomware.live, with a link |
| RansomFeed | api.ransomfeed.it/country/Canada | CC BY 4.0 | RansomFeed by Dario Fadda, with a link |
| Who Lost My Data? | wholostmydata.com/ca/news/ (HTML) | No licence stated, so we keep facts and links only | Who Lost My Data?, with a link |
| Incident Watch Canada | incidents.hack-canada.ca (not polled: robots.txt disallows automated access) | Terms not readable by automated tools; needs a manual check | Incident Watch Canada, with a link; unverified claims |
| RansomLook (cross-check only) | ransomlook.io/api/posts/{year}/{month} | CC BY 4.0 | Also seen on RansomLook, with a link |
| Seed | app/seed.py | each entry cites its sources | per source |

## Seed (verified 2026-12-22)

| Breach | Lead figure | Other figures (count_note) | HQ pin | Sources |
|---|---|---|---|---|
| Canadian Tire, Oct 2025 | 38,306,562 email addresses | about 42M records | Toronto ON | HIBP, company notice |
| Bell, May 2017 | 2,231,256 email addresses | Bell: about 1.9M emails and 1,700 names | Montréal QC | HIBP, CBC |
| Canada Goose, Jul 2025 | 581,877 email addresses | about 920k records; Canada Goose blames a third party | Toronto ON | HIBP |
| Canada Life, Apr 2026 | 237,810 email addresses | news: up to 70,000 people; threat actor claims 5.5M | Winnipeg MB | HIBP, Insurance Business |
| Government of Alberta, Dec 2026 | 350,000 people (estimate) | the leak mixes real and fictitious records | Edmonton AB | Global News, CTV News |

## Schema (sql/schema.sql)

- `feeds`: one row per source, with its endpoint, terms page, licence, credit line and status (ok, unavailable, not_configured, never_polled).
- `breaches`: the fields from plan v2 (slug, organisation, dates, affected_count, count_unit, count_note, status, data_classes, filter_groups, hq_city, province, location, location_precision, summary, review_state), plus `also_seen_in` and the audit-only `raw`.
- `sources`: the links for each breach, with retrieval time, licence and credit line.
- `hibp_candidates`: the review queue of HIBP breaches that look Canadian.
- `correction_requests`
- `ingest_runs`: a log of every poll, with items seen, new and changed.

## API

Public endpoints, approved entries only:
- GET /health
- GET /feeds
- GET /breaches, with filters from, to, filter_group, status, kind, province, source and min_count
- GET /breaches/geojson
- GET /breaches/{id or slug}, which includes the source links
- GET /stats, by year, data type, province and status
- POST /corrections

Admin endpoints, which need the X-Admin-Token header:
- POST /admin/poll
- GET /review/pending
- PATCH /review/breaches/{id}
- GET and PATCH /review/candidates
- GET and PATCH /review/corrections

Interactive docs are at /docs.

## Run (Kurian's PC, local only — no paid hosting until Kurian approves)

```
docker compose up --build                     # API on http://localhost:8000/docs
# optional: set ADMIN_TOKEN, RANSOMWARE_LIVE_API_KEY, CBM_CONTACT, CORS_ORIGINS in a .env file
pytest -q                                     # needs DATABASE_URL pointing at PostGIS
```

## Live check (2026-12-22, real feeds read in Kurian's Chrome)

The workspace can't reach the feed sites, and Kurian's PC was offline to the device bridge, so the full backend
could not poll from his PC. Instead each live feed was opened in his Chrome, its real response was checked against
the adapter's field mapping, and real records were added to the tests.

| Feed | Live result | What changed |
|---|---|---|
| HIBP | 200 OK, 1,063 breaches. All 4 hand-picked breaches found; counts match the seed exactly (Bell2017 2,231,256; CanadaGoose 581,877; CanadaLife 237,810; CanadianTire 38,306,562). 5 review hints: Bell (2014), FairVoteCanada, GolfCanada, SchoolDistrict42, ShopperPlus. | none; note Giant Tiger (a Canadian breach in WLMD) has no .ca/"Canada" hint, so hints miss some |
| Ransomware.live | 200 OK, 1,234 Canadian victims (2016–Dec 22 2026), all with name, group and date. Fields: post_title, group_name, published, discovered, activity, website, post_url, description, data_size, ransom. | `published` is the leak-post date, so it now goes to disclosed_date, not breach_date. `post_url` is the leak site (.onion) and is never stored or linked. |
| RansomFeed | 200 OK, but only the latest 100 Canadian claims (Nov 16 – Dec 22 2026); `?page=2` returns nothing. city/region empty on all 100. | Daily polling builds history from now on; older claims need another endpoint (open question). |
| Who Lost My Data? | 200 OK, server-rendered HTML: 70 entries under 63 date headings (h2), each org in h3 with a link to its WLMD page, 98 report links in total, none missing. 16 headings are month-only ("December 2026"). | Month-only dates are now stored as the 1st with `date_precision = 'month'`. Name matching also accepts one name starting with the other, so 4 entries merge into seed breaches (Government of Alberta, Canada Life, Canadian Tire…, Bell (2017)); the other 66 would be held for review. |
| Incident Watch Canada | Page opened once in Kurian's Chrome. About page states no licence. robots.txt closes its data file and RSS feeds to all crawlers; AI crawlers may read only the pages about the site. Most entries are unverified claims (2,185 potential incidents since Feb 2014). | Registered as a source, not polled. |

## Local end-to-end run on Kurian's PC (2026-12-22, PostgreSQL 16.16 + PostGIS 3.7, Python 3.12, no Docker)

Folder: C:\Users\kgeor\Desktop\cbm (local only, nothing deployed, nothing committed). 13/13 tests pass there,
including a full real poll of every feed. Backend served on http://127.0.0.1:8000 and checked through the API.

| Feed | Status | Items read | Result |
|---|---|---|---|
| HIBP | ok | 4 hand-picked | refreshed the 4 seed breaches; 5 Canadian-looking breaches queued as review hints |
| Ransomware.live (free API, no key yet) | ok | 1,234 | 1,231 claims (3 duplicates merged) |
| RansomFeed | ok | 100 | 43 new claims; 57 matched Ransomware.live claims |
| Who Lost My Data? | ok | 70 | 61 new entries pending review; 9 merged into existing breaches (4 seed + 5 claims) |
| RansomLook (cross-check) | ok | 3,101 posts | 123 existing claims marked "also seen on RansomLook"; none added |
| Incident Watch Canada | not_configured | 0 | not polled, by design |

API totals: 1,279 approved entries shown (5 confirmed, 1,274 claimed), 61 pending review, 5 on the map (only
breaches with a reviewed HQ location are pinned). No .onion or magnet links stored.

Fix from this run: writing 1,234 rows one statement at a time took minutes on this PC (low free memory), so each
feed's rows are now written in two batched calls (`db.upsert_breaches`); Ransomware.live now stores in ~11 s.
The full-poll test now runs last so its live rows don't affect the other tests.

### v0.2.7 (2026-12-23): review comments fixed and Nova's queue decisions

- PC-only: docker-compose publishes the DB and API on 127.0.0.1 only; `start_backend.bat` runs the API on
  127.0.0.1:8000 without Docker. Admin token compared with `secrets.compare_digest`.
- `GET /breaches/{id or slug}`: odd, non-ASCII or too-large ids and invalid slugs return 404 (not 500).
- Name matching: a prefix match also needs the same first word ("Bell (2017)" = "Bell Canada", "Bell" !=
  "Bellwether"); names that normalise to nothing never key a claim or match.
- Only `https://` source links are stored (never .onion, magnet: or .torrent), for every feed.
- Seed: Canada Life breach date now HIBP's (2026-04-20, cited); Canada Goose threat actor removed (uncited);
  Alberta's 350,000 is flagged `count_is_estimate` and labelled "350,000 people (estimate)".
- Nova, Dec 23: HIBP Bell (2014), FairVoteCanada, GolfCanada, SchoolDistrict42 and ShopperPlus added to the
  hand-picked list - each confirmed Canadian on its HIBP page. HIBP breaches HIBP hasn't verified (e.g. Golf
  Canada, "allegedly sourced") are held for review instead of shown.
- Nova, Dec 23: ransomware claims are listed (and counted by province when known), never pinned; only confirmed
  breaches are pinned. A claim becomes confirmed when a company notice / news (Who Lost My Data) or HIBP matches it.
- CORS: local frontend dev servers http://localhost:5173 and http://127.0.0.1:5173 allowed by default.

### Ransomware.live PRO key (2026-12-22, on Kurian's PC)

`app/config.py` now loads the local `.env` itself (python-dotenv; real environment variables win), so the key
works without Docker. Key loaded from `.env` (never printed). PRO endpoint `/victims/?country=CA` answered with
`{client, filters, count, victims}`: 1,234 Canadian victims, fields activity, attackdate, country, data_size,
description, discovered, group, id, infostealer, permalink, post_url, press, ransom, screenshot, victim, website.
The adapter mapped all 1,234 in ~13 s: every row has an attack date and a post date; source links are
Ransomware.live permalinks (www.ransomware.live/id/...), 0 .onion links. post_url and screenshot are never stored.

## Tested (2026-12-22, cloud workspace, PostgreSQL 16 + PostGIS 3.4)

13 of 13 tests pass, on a real database with no mock breaches. They cover:
- the seed figures, units, labels and source links;
- the filters and GeoJSON;
- the hand-picked HIBP rule;
- the 30-minute polling limit;
- corrections and review;
- field mapping on real records from the live check above (Ransomware.live, RansomFeed, HIBP counts, WLMD markup and seed matching).

Feed-down check: the workspace can't reach the four feed sites. All four were correctly marked unavailable, nothing was added, and Incident Watch Canada showed not_configured (not polled, by design).

The Who Lost My Data parser was tested on the page's observed layout using one real entry (Canada Life). That entry merged into the existing Canada Life breach instead of creating a duplicate.

**Not yet tested:** live polls against the real feeds, including the real Who Lost My Data HTML. That run is planned for Kurian's PC.

## Still to do

1. Run the backend itself on Kurian's PC (docker compose) for a full end-to-end poll; the mapping is already checked against live data.
2. Ransomware.live PRO key: created by Nova on Dec 22 (0 / 500,000 calls). Kurian pastes it into `RANSOMWARE_LIVE_API_KEY` in the local `.env` on his PC (never in code, Drive or GitHub). With the key set, the backend calls `https://api-pro.ransomware.live/victims/?country=CA`; the PRO response shape is checked on the first run.
3. Incident Watch Canada: permission request drafted to levelup@hack-canada.ca (03 Prototype); manual-only until they say yes.
4b. RansomLook — added as a cross-check only (Nova, Dec 22). Data is CC BY 4.0 (README of github.com/RansomLook/RansomLook). Its posts have no country field, so it never adds a victim. Each daily poll reads this month's and last month's posts (/api/posts/{year}/{month}) and marks an existing ransomware claim with the same victim + group as also seen on RansomLook, with a credit link to ransomlook.io. Only post_title, group_name and discovered are read; `link` (leak site), `magnet` (stolen-file download) and `screen` are never read or stored. Live check: 1,795 posts in Dec 2026; Trevali and Lean Industries (group "the gentlemen") match RansomFeed claims.
4d. Incident Watch Canada request — Nova decided Kurian sends it himself from kuriangeorgebinu04@gmail.com; Claude only prepares a Gmail draft and never sends it.
4c. RansomFeed history before Nov 2026: not pursued for now (Nova, Dec 22); daily polling builds it forward.
4. Review pass: enter HQ locations and our own summaries for Who Lost My Data entries and ransomware claims.
5. Add per-IP rate limiting before any public deploy.
6. Commit to GitHub after CrewAI sign-off.
