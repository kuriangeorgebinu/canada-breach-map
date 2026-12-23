"""Daily polling. Each feed runs on its own: one feed failing never blocks or alters the others, and a failed poll
leaves existing rows untouched (the feed is just marked 'unavailable' with the error). No feed is polled more
often than MIN_POLL_SECONDS (Ransomware.live terms: not faster than its 30-minute cache)."""
from __future__ import annotations

import logging

from . import config, db
from .feeds.sources import ADAPTERS, MATCH_BY_NAME, FeedNotConfigured, FeedUnavailable
from .seed import SEED_BREACHES

log = logging.getLogger("cbm.poller")


def load_seed() -> int:
    with db.connect() as conn:
        for r in SEED_BREACHES:
            db.upsert_breach(conn, {**r, "kind": "data_breach", "status": "confirmed", "source_feed": "seed",
                                    "review_state": "approved", "raw": {"seed": True}})
        db.set_feed_status(conn, "seed", "ok", len(SEED_BREACHES))
    log.info("seed loaded: %d breaches", len(SEED_BREACHES))
    return len(SEED_BREACHES)


def _too_soon(conn, name: str) -> bool:
    row = conn.execute("""SELECT 1 FROM ingest_runs WHERE feed = %s AND status IN ('ok', 'unavailable')
                          AND started_at > now() - make_interval(secs => %s) LIMIT 1""",
                       (name, config.MIN_POLL_SECONDS)).fetchone()
    return row is not None


def _store(conn, name: str, result: dict) -> tuple[int, int]:
    rows = []
    for r in result["rows"]:
        if name in MATCH_BY_NAME:
            match = db.find_match(conn, r["org_name"], r.get("disclosed_date") or r.get("breach_date"))
            if match:                                   # same breach already known: add the links, no new row
                db.mark_seen_in(conn, match, name)
                db.add_sources(conn, match, name, r["sources"])
                continue
        rows.append(r)
    new = db.upsert_breaches(conn, rows)
    crosscheck = result.get("crosscheck") or {}
    if crosscheck:                                     # RansomLook: only marks claims we already have
        found = conn.execute("SELECT id, dedupe_key FROM breaches WHERE kind = 'ransomware_claim' AND dedupe_key = ANY(%s)",
                             (list(crosscheck),)).fetchall()
        for row in found:
            db.mark_seen_in(conn, row["id"], name)
            db.add_sources(conn, row["id"], name, [(name, "https://www.ransomlook.io", "RansomLook")])
        return len(crosscheck), 0
    for c in result.get("candidates", []):
        conn.execute("""INSERT INTO hibp_candidates (name, title, domain, pwn_count, hint)
                        VALUES (%(name)s, %(title)s, %(domain)s, %(pwn_count)s, %(hint)s)
                        ON CONFLICT (name) DO UPDATE SET last_seen = now(), pwn_count = EXCLUDED.pwn_count""", c)
    return len(result["rows"]), new


def poll_feed(name: str, force: bool = False) -> dict:
    fetch = ADAPTERS[name]
    with db.connect() as conn:
        if not force and _too_soon(conn, name):
            return {"feed": name, "status": "skipped", "items": 0, "new": 0,
                    "error": f"polled less than {config.MIN_POLL_SECONDS // 60} minutes ago"}
        run_id = conn.execute("INSERT INTO ingest_runs (feed) VALUES (%s) RETURNING id", (name,)).fetchone()["id"]
    status, items, new, error = "ok", 0, 0, None
    try:
        result = fetch()
        with db.connect() as conn:                     # one transaction: all rows from this poll or none
            items, new = _store(conn, name, result)
    except FeedNotConfigured as exc:
        status, error = "not_configured", str(exc)
    except FeedUnavailable as exc:
        status, error = "unavailable", str(exc)
    except Exception as exc:                           # bad data shape etc.: still "unavailable", never invented
        log.exception("poll %s failed", name)
        status, error = "unavailable", f"{exc.__class__.__name__}: {exc}"
    with db.connect() as conn:
        db.set_feed_status(conn, name, status, items, error)
        conn.execute("""UPDATE ingest_runs SET finished_at = now(), status = %s, items_seen = %s, new_items = %s,
                        changed = %s, error = %s WHERE id = %s""",
                     (status, items, new, max(items - new, 0), error, run_id))
    log.info("poll %s: %s (%d items, %d new)%s", name, status, items, new, f" - {error}" if error else "")
    return {"feed": name, "status": status, "items": items, "new": new, "error": error}


def poll_all(force: bool = False) -> list[dict]:
    return [poll_feed(name, force) for name in ADAPTERS]
