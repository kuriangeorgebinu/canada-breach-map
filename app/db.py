"""Postgres access: schema setup, upserts and queries. Plain SQL via psycopg 3 (no ORM, easy to review)."""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from . import config
from .classify import filter_groups, first_word, norm_org

SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"

# name, title, endpoint, terms page, licence, attribution shown (with a link) wherever the data appears
FEEDS = [
    ("seed", "Curated seed (cited company notices, news and HIBP)", None, None, None,
     "Each breach links to the reports its facts came from"),
    ("hibp", "Have I Been Pwned - public breach catalogue", "https://haveibeenpwned.com/api/v3/breaches",
     "https://haveibeenpwned.com/API/v3#License", "CC BY 4.0",
     "Source: Have I Been Pwned (https://haveibeenpwned.com), CC BY 4.0"),
    ("ransomware_live", "Ransomware.live - Canadian victims", "https://api.ransomware.live/v2/countryvictims/CA",
     "https://www.ransomware.live/t&c", "Non-commercial use with attribution; no re-serving of its data",
     "Source: Ransomware.live (https://www.ransomware.live)"),
    ("ransomfeed", "RansomFeed - Canadian claims", "https://api.ransomfeed.it/country/Canada",
     "https://ransomfeed.it", "CC BY 4.0", "Source: RansomFeed by Dario Fadda (https://ransomfeed.it), CC BY 4.0"),
    ("ransomlook", "RansomLook - cross-check of ransomware claims", "https://www.ransomlook.io/api/posts/{year}/{month}",
     "https://github.com/RansomLook/RansomLook#license", "CC BY 4.0 (website, API responses and datasets)",
     "Also seen on RansomLook (https://www.ransomlook.io), CC BY 4.0"),
    ("who_lost_my_data", "Who Lost My Data? - Canadian breaches", config.WHO_LOST_MY_DATA_URL,
     "https://www.wholostmydata.com/ca/news/", "No licence stated; facts and links only, summaries in our own words",
     "Source: Who Lost My Data? (https://www.wholostmydata.com/ca/news/)"),
    ("incident_watch_canada", "Incident Watch Canada (joins RansomFeed, Ransomware.live, RansomLook)",
     config.INCIDENT_WATCH_CANADA_URL, "https://incidents.hack-canada.ca/",
     "No licence stated (About page, checked Dec 22 2026); robots.txt closes its data file and feeds to all crawlers, so not polled",
     "Source: Incident Watch Canada (https://incidents.hack-canada.ca/) - unverified claims, not confirmed incidents"),
]
FEED_META = {f[0]: {"licence": f[4], "attribution": f[5]} for f in FEEDS}


@contextmanager
def connect():
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        yield conn


def init_schema() -> None:
    with connect() as conn:
        conn.execute(SCHEMA.read_text())
        for name, title, url, terms, licence, attribution in FEEDS:
            conn.execute(
                """INSERT INTO feeds (name, title, url, terms_url, licence, attribution) VALUES (%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (name) DO UPDATE SET title = EXCLUDED.title, url = EXCLUDED.url,
                       terms_url = EXCLUDED.terms_url, licence = EXCLUDED.licence, attribution = EXCLUDED.attribution""",
                (name, title, url, terms, licence, attribution))


UPSERT = """
INSERT INTO breaches (dedupe_key, slug, org_name, org_norm, title, kind, status, breach_date, disclosed_date,
                      affected_count, count_unit, count_note, data_classes, filter_groups, sector, threat_actor,
                      hq_city, province, location, location_precision, source_feed, review_state, raw,
                      date_precision, count_is_estimate)
VALUES (%(dedupe_key)s, %(slug)s, %(org_name)s, %(org_norm)s, %(title)s, %(kind)s, %(status)s, %(breach_date)s,
        %(disclosed_date)s, %(affected_count)s, %(count_unit)s, %(count_note)s, %(data_classes)s, %(filter_groups)s,
        %(sector)s, %(threat_actor)s, %(hq_city)s, %(province)s,
        CASE WHEN %(lon)s::float8 IS NULL THEN NULL
             ELSE ST_SetSRID(ST_MakePoint(%(lon)s::float8, %(lat)s::float8), 4326)::geography END,
        %(location_precision)s, %(source_feed)s, %(review_state)s, %(raw)s,
        %(date_precision)s, %(count_is_estimate)s)
ON CONFLICT (dedupe_key) DO UPDATE SET
    updated_at     = now(),
    -- a feed refreshes its own facts but never wipes curated values, locations or review decisions
    slug           = COALESCE(breaches.slug, EXCLUDED.slug),
    title          = COALESCE(breaches.title, EXCLUDED.title),
    status         = CASE WHEN 'confirmed' IN (breaches.status, EXCLUDED.status) THEN 'confirmed' ELSE 'claimed' END,
    breach_date    = COALESCE(breaches.breach_date, EXCLUDED.breach_date),
    disclosed_date = COALESCE(breaches.disclosed_date, EXCLUDED.disclosed_date),
    affected_count = CASE WHEN breaches.source_feed = 'seed' THEN breaches.affected_count
                          ELSE COALESCE(EXCLUDED.affected_count, breaches.affected_count) END,
    count_unit     = CASE WHEN breaches.source_feed = 'seed' THEN breaches.count_unit
                          ELSE COALESCE(EXCLUDED.count_unit, breaches.count_unit) END,
    count_note     = CASE WHEN breaches.source_feed = 'seed' THEN breaches.count_note
                          ELSE COALESCE(EXCLUDED.count_note, breaches.count_note) END,
    data_classes   = COALESCE(breaches.data_classes, EXCLUDED.data_classes),
    filter_groups  = COALESCE(breaches.filter_groups, EXCLUDED.filter_groups),
    sector         = COALESCE(breaches.sector, EXCLUDED.sector),
    threat_actor   = COALESCE(breaches.threat_actor, EXCLUDED.threat_actor),
    also_seen_in   = CASE WHEN EXCLUDED.source_feed = breaches.source_feed
                               OR EXCLUDED.source_feed = ANY(breaches.also_seen_in) THEN breaches.also_seen_in
                          ELSE array_append(breaches.also_seen_in, EXCLUDED.source_feed) END,
    raw            = CASE WHEN EXCLUDED.source_feed = breaches.source_feed THEN EXCLUDED.raw ELSE breaches.raw END
RETURNING id, (xmax = 0) AS inserted
"""

FIELDS = ["dedupe_key", "slug", "org_name", "title", "kind", "status", "breach_date", "disclosed_date",
          "affected_count", "count_unit", "count_note", "data_classes", "sector", "threat_actor", "hq_city",
          "province", "lon", "lat", "source_feed", "review_state"]


def _params(r: dict) -> dict:
    p = {k: r.get(k) for k in FIELDS}
    p["org_norm"] = norm_org(r["org_name"])
    p["filter_groups"] = filter_groups(r.get("data_classes"))
    p["location_precision"] = "hq_city_approximate" if r.get("lon") is not None else "none"
    p["review_state"] = r.get("review_state") or "pending"
    p["raw"] = json.dumps(r["raw"]) if r.get("raw") is not None else None
    p["date_precision"] = r.get("date_precision") or "day"
    p["count_is_estimate"] = bool(r.get("count_is_estimate"))
    return p


def upsert_breach(conn, r: dict) -> tuple[int, bool]:
    row = conn.execute(UPSERT, _params(r)).fetchone()
    add_sources(conn, row["id"], r["source_feed"], r.get("sources") or [])
    return row["id"], row["inserted"]


def upsert_breaches(conn, rows: list[dict]) -> int:
    """Batch version for a whole feed: two batched round trips instead of two per row (much faster on a slow or
    busy machine). Rows with the same dedupe_key in one batch are merged by Postgres one after the other."""
    if not rows:
        return 0
    new = 0
    with conn.cursor() as cur:
        cur.executemany(UPSERT, [_params(r) for r in rows], returning=True)
        ids = []
        while True:
            res = cur.fetchone()
            ids.append(res["id"])
            new += int(res["inserted"])
            if not cur.nextset():
                break
        src = []
        for bid, r in zip(ids, rows):
            for provider, url, label in r.get("sources") or []:
                if not safe_link(url):
                    continue
                meta = FEED_META.get(provider, {})
                src.append((bid, provider, url, label, meta.get("licence"), meta.get("attribution")))
        if src:
            cur.executemany(
                """INSERT INTO sources (breach_id, provider, url, label, licence, attribution_text)
                   VALUES (%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (breach_id, url) DO UPDATE SET retrieved_at = now()""", src)
    return new


def safe_link(url) -> bool:
    """Only plain https links are stored: never .onion leak sites, magnet links or torrent files."""
    u = str(url or "").strip().lower()
    return (u.startswith("https://") and ".onion" not in u and not u.startswith("magnet:")
            and not u.split("?")[0].endswith(".torrent"))


def add_sources(conn, breach_id: int, feed: str, sources) -> None:
    """sources: (provider, url, label). A provider that is a feed name gets that feed's licence and credit line."""
    for provider, url, label in sources:
        if not safe_link(url):
            continue
        meta = FEED_META.get(provider, {})
        conn.execute(
            """INSERT INTO sources (breach_id, provider, url, label, licence, attribution_text)
               VALUES (%s,%s,%s,%s,%s,%s)
               ON CONFLICT (breach_id, url) DO UPDATE SET retrieved_at = now()""",
            (breach_id, provider, url, label, meta.get("licence"), meta.get("attribution")))


def find_match(conn, org_name: str, when: str | None) -> int | None:
    """An existing breach for the same organisation within DEDUPE_WINDOW_DAYS, or None. Names match when the
    normalised names are equal, or when one starts with the other AND both names have the same first word
    ('Bell (2017)' / 'Bell Canada' match; 'Bell' / 'Bellwether' don't). A date is needed on both sides and an
    empty normalised name never matches; anything less certain becomes its own row for review."""
    n = norm_org(org_name)
    if not when or len(n) < 4:
        return None
    rows = conn.execute(
        """SELECT id, org_name, org_norm FROM breaches
           WHERE (org_norm = %(n)s OR org_norm LIKE %(n)s || '%%' OR %(n)s LIKE org_norm || '%%')
             AND length(org_norm) >= 4 AND review_state <> 'rejected'
             AND (abs(COALESCE(disclosed_date, breach_date) - %(d)s::date) <= %(w)s
                  OR abs(COALESCE(breach_date, disclosed_date) - %(d)s::date) <= %(w)s)
           ORDER BY (org_norm = %(n)s) DESC, id""",
        {"n": n, "d": when, "w": config.DEDUPE_WINDOW_DAYS}).fetchall()
    fw = first_word(org_name)
    for r in rows:
        if r["org_norm"] == n or (fw and first_word(r["org_name"]) == fw):
            return r["id"]
    return None


CONFIRMING_FEEDS = {"seed", "hibp", "who_lost_my_data"}   # company notices / news / HIBP corroborate a claim


def mark_seen_in(conn, breach_id: int, feed: str) -> None:
    conn.execute("""UPDATE breaches SET updated_at = now(),
                        status = CASE WHEN %s THEN 'confirmed' ELSE status END,
                        also_seen_in = CASE WHEN %s = source_feed OR %s = ANY(also_seen_in) THEN also_seen_in
                                            ELSE array_append(also_seen_in, %s) END
                    WHERE id = %s""", (feed in CONFIRMING_FEEDS, feed, feed, feed, breach_id))


def set_feed_status(conn, feed: str, status: str, items: int = 0, error: str | None = None) -> None:
    conn.execute(
        """UPDATE feeds SET status = %s, last_attempt = now(),
               last_success = CASE WHEN %s = 'ok' THEN now() ELSE last_success END,
               last_error = %s, items_last_run = %s WHERE name = %s""",
        (status, status, error, items, feed))


# Public projection: no raw source records are ever served (metadata only; we don't re-serve any feed).
SELECT_BREACH = """
SELECT b.id, b.slug, b.org_name, b.title, b.summary, b.kind, b.status,
       CASE b.status WHEN 'claimed' THEN 'Claimed by ransomware group, unverified' ELSE 'Confirmed' END AS status_label,
       b.breach_date, b.disclosed_date, b.date_precision, b.affected_count, b.count_unit,
       CASE WHEN b.affected_count IS NULL THEN NULL
            ELSE to_char(b.affected_count, 'FM999,999,999,999') || ' ' ||
                 replace(COALESCE(b.count_unit, ''), '_', ' ') ||
                 CASE WHEN b.count_is_estimate THEN ' (estimate)' ELSE '' END END AS count_label,
       b.count_is_estimate, b.count_note, b.data_classes, b.filter_groups, b.sector, b.threat_actor, b.hq_city, b.province,
       ST_X(b.location::geometry) AS lon, ST_Y(b.location::geometry) AS lat, b.location_precision,
       b.source_feed, b.also_seen_in, b.review_state, b.created_at, b.updated_at
FROM breaches b
"""
