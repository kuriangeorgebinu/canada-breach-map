"""Canada Breach Map - backend API (FastAPI), v0.2 aligned to Linda's plan v2.

Public (approved entries only):
GET  /health                       liveness + DB check
GET  /feeds                        every source: status, licence, terms page, attribution (for the sources page)
GET  /breaches                     list; filters: from, to, filter_group, status, kind, province, source, min_count
GET  /breaches/geojson             same filters, located breaches only, as a GeoJSON FeatureCollection
GET  /breaches/{id or slug}        detail card with all its source links
GET  /stats                        totals by year, data type, province and status
POST /corrections                  correction / takedown request from an organisation

Admin (header X-Admin-Token = ADMIN_TOKEN):
POST  /admin/poll                  run all feeds now (?force=true ignores the 30-minute minimum)
GET   /review/pending              entries waiting for review (location, own-words summary)
PATCH /review/breaches/{id}        set HQ city/province/point, summary, review_state
GET   /review/candidates           HIBP breaches that look Canadian but aren't on the hand-picked list
PATCH /review/candidates/{name}    record a decision (added / rejected)
GET   /review/corrections          open correction requests
PATCH /review/corrections/{id}     resolve or reject (clears the contact email)
"""
from __future__ import annotations

import logging
import re
import secrets
import threading
from contextlib import asynccontextmanager
from datetime import date
from typing import Literal

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field

from . import config, db, poller
from .classify import FILTER_GROUPS

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("uvicorn.access").disabled = True     # no request logs (privacy plan: nothing about visitors kept)
log = logging.getLogger("cbm")
scheduler = BackgroundScheduler(timezone=config.POLL_TZ)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_schema()
    poller.load_seed()
    scheduler.add_job(poller.poll_all, CronTrigger(hour=config.POLL_HOUR, minute=0, timezone=config.POLL_TZ),
                      id="daily-poll", replace_existing=True)
    scheduler.start()
    if config.POLL_ON_STARTUP:
        threading.Thread(target=poller.poll_all, daemon=True, name="startup-poll").start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="Canada Breach Map API", version="0.2.0", lifespan=lifespan)
if config.CORS_ORIGINS:
    app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["GET", "POST"],
                       allow_headers=["Content-Type"])


def admin(x_admin_token: str = Header("")):
    if not config.ADMIN_TOKEN or not secrets.compare_digest(x_admin_token.encode(), config.ADMIN_TOKEN.encode()):
        raise HTTPException(403, "admin token required")


@app.get("/health")
def health():
    with db.connect() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/feeds")
def feeds():
    with db.connect() as conn:
        rows = conn.execute("""SELECT name, title, url, terms_url, licence, attribution, status, last_attempt,
                                      last_success, last_error, items_last_run FROM feeds ORDER BY name""").fetchall()
    return {"feeds": rows}


def _filters(date_from, date_to, filter_group, status, kind, province, source, min_count, review="approved"):
    where, params = [], []
    if review:
        where.append("b.review_state = %s"); params.append(review)
    if date_from:
        where.append("COALESCE(b.breach_date, b.disclosed_date) >= %s"); params.append(date_from)
    if date_to:
        where.append("COALESCE(b.breach_date, b.disclosed_date) <= %s"); params.append(date_to)
    if filter_group:
        where.append("%s = ANY(b.filter_groups)"); params.append(filter_group)
    if status:
        where.append("b.status = %s"); params.append(status)
    if kind:
        where.append("b.kind = %s"); params.append(kind)
    if province:
        where.append("b.province = %s"); params.append(province.upper())
    if source:
        where.append("(b.source_feed = %s OR %s = ANY(b.also_seen_in))"); params += [source, source]
    if min_count is not None:
        where.append("b.affected_count >= %s"); params.append(min_count)
    return (" WHERE " + " AND ".join(where)) if where else "", params


class Filters:
    def __init__(self, date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
                 filter_group: Literal[FILTER_GROUPS] | None = None,  # type: ignore[valid-type]
                 status: Literal["confirmed", "claimed"] | None = None,
                 kind: Literal["data_breach", "ransomware_claim"] | None = None,
                 province: str | None = Query(None, min_length=2, max_length=2), source: str | None = None,
                 min_count: int | None = Query(None, ge=0)):
        self.args = (date_from, date_to, filter_group, status, kind, province, source, min_count)


ORDER = " ORDER BY COALESCE(b.breach_date, b.disclosed_date) DESC NULLS LAST, b.id DESC"


@app.get("/breaches")
def breaches(f: Filters = Depends(), limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0)):
    where, params = _filters(*f.args)
    with db.connect() as conn:
        rows = conn.execute(db.SELECT_BREACH + where + ORDER + " LIMIT %s OFFSET %s", params + [limit, offset]).fetchall()
        total = conn.execute("SELECT count(*) AS n FROM breaches b" + where, params).fetchone()["n"]
    return {"total": total, "count": len(rows), "breaches": rows}


@app.get("/breaches/geojson")
def breaches_geojson(f: Filters = Depends()):
    where, params = _filters(*f.args)
    # Pins only for confirmed breaches; unconfirmed ransomware claims stay in the list and province view.
    where += " AND b.location IS NOT NULL AND b.status = 'confirmed'"
    with db.connect() as conn:
        rows = conn.execute(db.SELECT_BREACH + where + ORDER, params).fetchall()
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r.pop("lon"), r.pop("lat")]},
              "properties": r} for r in rows]
    return {"type": "FeatureCollection", "features": feats}


def _sources(conn, breach_id):
    return conn.execute("""SELECT provider, url, label, retrieved_at, licence, attribution_text FROM sources
                           WHERE breach_id = %s ORDER BY id""", (breach_id,)).fetchall()


SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")


@app.get("/breaches/{key}")
def breach(key: str):
    if key.isascii() and key.isdigit() and len(key) <= 18:          # fits a BIGINT
        sql, arg = db.SELECT_BREACH + " WHERE b.id = %s AND b.review_state = 'approved'", int(key)
    elif SLUG_RE.match(key):
        sql, arg = db.SELECT_BREACH + " WHERE b.slug = %s AND b.review_state = 'approved'", key
    else:
        raise HTTPException(404, "breach not found")
    with db.connect() as conn:
        row = conn.execute(sql, (arg,)).fetchone()
        if not row:
            raise HTTPException(404, "breach not found")
        row["sources"] = _sources(conn, row["id"])
    return row


@app.get("/stats")
def stats():
    q = "FROM breaches b WHERE b.review_state = 'approved'"
    with db.connect() as conn:
        by_year = conn.execute(f"""SELECT extract(year FROM COALESCE(b.breach_date, b.disclosed_date))::int AS year,
                                          count(*) AS breaches {q} GROUP BY 1 ORDER BY 1 NULLS LAST""").fetchall()
        by_group = conn.execute(f"""SELECT g AS filter_group, count(*) AS breaches
                                    {q.replace('FROM breaches b', 'FROM breaches b, unnest(b.filter_groups) g')}
                                    GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        by_prov = conn.execute(f"""SELECT COALESCE(b.province, 'unknown') AS province, count(*) AS breaches
                                   {q} GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        by_status = conn.execute(f"SELECT b.status, count(*) AS breaches {q} GROUP BY 1").fetchall()
        unlocated = conn.execute(f"SELECT count(*) AS n {q} AND b.location IS NULL").fetchone()["n"]
        pending = conn.execute("SELECT count(*) AS n FROM breaches WHERE review_state = 'pending'").fetchone()["n"]
    # Counts mix units (people / email addresses / records), so no grand total of affected is given.
    return {"by_year": by_year, "by_filter_group": by_group, "by_province": by_prov, "by_status": by_status,
            "unlocated": unlocated, "pending_review": pending}


class CorrectionIn(BaseModel):
    organisation: str = Field(min_length=2, max_length=200)
    breach_id: int | None = None
    message: str = Field(min_length=10, max_length=5000)
    contact_email: EmailStr | None = None


@app.post("/corrections", status_code=201)
def corrections(c: CorrectionIn):
    with db.connect() as conn:
        if c.breach_id is not None and not conn.execute("SELECT 1 FROM breaches WHERE id = %s", (c.breach_id,)).fetchone():
            raise HTTPException(422, "unknown breach_id")
        rid = conn.execute("""INSERT INTO correction_requests (organisation, breach_id, message, contact_email)
                              VALUES (%s,%s,%s,%s) RETURNING id""",
                           (c.organisation, c.breach_id, c.message, c.contact_email)).fetchone()["id"]
    return {"id": rid, "status": "open"}


# ---------------------------------------------------------------- admin / review
@app.post("/admin/poll", dependencies=[Depends(admin)])
def admin_poll(force: bool = False):
    return {"results": poller.poll_all(force)}


@app.get("/review/pending", dependencies=[Depends(admin)])
def review_pending(limit: int = Query(200, le=2000)):
    with db.connect() as conn:
        rows = conn.execute(db.SELECT_BREACH + " WHERE b.review_state = 'pending'" + ORDER + " LIMIT %s",
                            (limit,)).fetchall()
        for r in rows:
            r["sources"] = _sources(conn, r["id"])
    return {"count": len(rows), "breaches": rows}


class ReviewIn(BaseModel):
    hq_city: str | None = None
    province: str | None = Field(None, min_length=2, max_length=2)
    lat: float | None = Field(None, ge=41, le=84)          # Canada's latitude range
    lon: float | None = Field(None, ge=-142, le=-52)
    summary: str | None = Field(None, max_length=2000)
    review_state: Literal["pending", "approved", "rejected"] | None = None


@app.patch("/review/breaches/{breach_id}", dependencies=[Depends(admin)])
def review_breach(breach_id: int, r: ReviewIn):
    if (r.lat is None) != (r.lon is None):
        raise HTTPException(422, "give both lat and lon")
    with db.connect() as conn:
        row = conn.execute(
            """UPDATE breaches SET updated_at = now(),
                   hq_city = COALESCE(%(hq_city)s, hq_city), province = COALESCE(upper(%(province)s), province),
                   location = CASE WHEN %(lon)s::float8 IS NULL THEN location
                                   ELSE ST_SetSRID(ST_MakePoint(%(lon)s::float8, %(lat)s::float8), 4326)::geography END,
                   location_precision = CASE WHEN %(lon)s::float8 IS NULL THEN location_precision
                                             ELSE 'hq_city_approximate' END,
                   summary = COALESCE(%(summary)s, summary), review_state = COALESCE(%(review_state)s, review_state)
               WHERE id = %(id)s RETURNING id""", {**r.model_dump(), "id": breach_id}).fetchone()
    if not row:
        raise HTTPException(404, "breach not found")
    return {"id": breach_id, "updated": True}


@app.get("/review/candidates", dependencies=[Depends(admin)])
def review_candidates():
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM hibp_candidates WHERE decision = 'pending' ORDER BY pwn_count DESC NULLS LAST").fetchall()
    return {"count": len(rows), "candidates": rows,
            "note": "To add one, put its name in KNOWN_CANADIAN_HIBP and mark it 'added'."}


class DecisionIn(BaseModel):
    decision: Literal["added", "rejected"]


@app.patch("/review/candidates/{name}", dependencies=[Depends(admin)])
def review_candidate(name: str, d: DecisionIn):
    with db.connect() as conn:
        row = conn.execute("UPDATE hibp_candidates SET decision = %s WHERE name = %s RETURNING name",
                           (d.decision, name)).fetchone()
    if not row:
        raise HTTPException(404, "candidate not found")
    return {"name": name, "decision": d.decision}


@app.get("/review/corrections", dependencies=[Depends(admin)])
def review_corrections():
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM correction_requests WHERE status = 'open' ORDER BY created_at").fetchall()
    return {"count": len(rows), "requests": rows}


class ResolveIn(BaseModel):
    status: Literal["resolved", "rejected"]


@app.patch("/review/corrections/{req_id}", dependencies=[Depends(admin)])
def resolve_correction(req_id: int, r: ResolveIn):
    with db.connect() as conn:
        row = conn.execute("""UPDATE correction_requests SET status = %s, resolved_at = now(), contact_email = NULL
                              WHERE id = %s RETURNING id""", (r.status, req_id)).fetchone()
    if not row:
        raise HTTPException(404, "request not found")
    return {"id": req_id, "status": r.status, "contact_email": "cleared"}
