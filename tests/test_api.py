"""Integration tests against a real Postgres/PostGIS (DATABASE_URL). No mock breaches: they check the cited seed,
the plan's labels and units, and that an unreachable feed is reported as unavailable without adding rows.
The Who Lost My Data parser test uses the page's observed layout around one real entry (Canada Life, Apr 20 2026,
reported by Insurance Business); its rows are removed again afterwards."""
import os
import secrets

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("POLL_ON_STARTUP", "false")
os.environ.setdefault("ADMIN_TOKEN", secrets.token_hex(16))   # random per test run


def _isolated_schema():
    """Run the tests in their own fresh schema (cbm_test) of the same database, so they never touch or depend on
    the data a local run has already polled. PostGIS stays in 'public' and is found through the search path."""
    import psycopg
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    base = os.environ.get("DATABASE_URL", "postgresql://cbm:cbm@localhost:5432/cbm")
    schema = os.environ.get("CBM_TEST_SCHEMA", "cbm_test")
    with psycopg.connect(base, autocommit=True) as c:
        c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        c.execute(f"CREATE SCHEMA {schema}")
    u = urlsplit(base)
    q = [(k, v) for k, v in parse_qsl(u.query) if k != "options"] + [("options", f"-csearch_path={schema},public")]
    os.environ["DATABASE_URL"] = urlunsplit(u._replace(query=urlencode(q)))


_isolated_schema()
from app import config, db, poller  # noqa: E402
from app.feeds import sources  # noqa: E402
from app.main import app  # noqa: E402

ADMIN = {"X-Admin-Token": config.ADMIN_TOKEN}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def by_slug(client, slug):
    r = client.get(f"/breaches/{slug}")
    assert r.status_code == 200, r.text
    return r.json()


def test_seed_figures_units_and_sources(client):
    ct = by_slug(client, "canadian-tire-2025")
    assert (ct["affected_count"], ct["count_unit"]) == (38306562, "email_addresses")
    assert ct["count_label"] == "38,306,562 email addresses"
    bell = by_slug(client, "bell-2017")
    assert (bell["affected_count"], bell["count_unit"]) == (2231256, "email_addresses")
    life = by_slug(client, "canada-life-2026")
    assert (life["affected_count"], life["count_unit"]) == (237810, "email_addresses")
    assert "70,000 people" in life["count_note"]
    ab = by_slug(client, "government-of-alberta-2026")
    assert (ab["affected_count"], ab["count_unit"]) == (350000, "people")
    assert {"health", "government_id_sin"} <= set(ab["filter_groups"])
    for b in (ct, bell, life, ab):
        assert b["status_label"] == "Confirmed"
        assert b["location_precision"] == "hq_city_approximate"
        assert b["sources"] and all(s["url"].startswith("https://") for s in b["sources"])
        assert "raw" not in b                                   # source records are never served
    hibp = [s for s in life["sources"] if s["provider"] == "hibp"][0]
    assert "CC BY 4.0" in hibp["attribution_text"]


def test_filters_and_geojson(client):
    assert client.get("/breaches", params={"filter_group": "payment_cards"}).json()["total"] == 2  # CT, Goose
    assert client.get("/breaches", params={"from": "2026-01-01"}).json()["total"] == 2           # Life, Alberta
    gj = client.get("/breaches/geojson").json()
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == 5
    assert client.get("/breaches", params={"filter_group": "nope"}).status_code == 422


def test_claim_rows_are_labelled_unverified(client):
    row = sources._claim_row("Example Victim Name", "SomeGroup", "ransomfeed", None, None, None,
                             "https://ransomfeed.it", "RansomFeed")
    assert row["status"] == "claimed" and row["affected_count"] is None


def test_hibp_hand_picked_only():
    assert sources.canadian_hint({"Name": "X", "Domain": "example.ca", "Title": "X"}) == "domain ends in .ca"
    assert "Bell2014" not in config.KNOWN_CANADIAN_HIBP     # HIBP's 2014 Bell breach is named "Bell"


WLMD_LAYOUT = """<html><body><nav><a href="/ca/">Home</a><h2>Menu</h2></nav><main>
<h2>20 April 2026</h2>
<h3><a href="/ca/breach/canada-life/">Canada Life</a></h3>
<p>Summary text on the site (not copied by us).</p>
<p><a href="https://www.insurancebusinessmag.com/ca/news/breaking-news/canada-life-breach-exposes-data-of-up-to-70000-people--mostly-customers-572504.aspx">Insurance Business</a></p>
</main><footer><a href="https://codi.nz">codi.nz</a></footer></body></html>"""


def test_wlmd_parser_and_merge_into_existing_breach(client):
    assert sources.parse_human_date("December 2026") == ("2026-12-01", "December 2026", "month")  # month kept as month
    entries = sources.parse_wlmd(WLMD_LAYOUT, config.WHO_LOST_MY_DATA_URL)
    assert len(entries) == 1
    e = entries[0]
    assert e["org"] == "Canada Life" and e["date"] == "2026-04-20"
    assert e["links"][0][1] == "Insurance Business"
    assert all("codi.nz" not in h for h, _ in e["links"])                         # footer skipped
    orig = sources.fetch_who_lost_my_data.__globals__["_get"]
    sources.fetch_who_lost_my_data.__globals__["_get"] = lambda url, accept: type("R", (), {"text": WLMD_LAYOUT})()
    try:
        result = sources.fetch_who_lost_my_data()
    finally:
        sources.fetch_who_lost_my_data.__globals__["_get"] = orig
    with db.connect() as conn:
        n_before = conn.execute("SELECT count(*) AS n FROM breaches").fetchone()["n"]
        poller._store(conn, "who_lost_my_data", result)
        assert conn.execute("SELECT count(*) AS n FROM breaches").fetchone()["n"] == n_before  # merged, no new row
        conn.rollback()


def test_corrections_and_review(client):
    r = client.post("/corrections", json={"organisation": "Canada Goose", "message": "Please check the record count."})
    assert r.status_code == 201
    rid = r.json()["id"]
    assert client.get("/review/corrections").status_code == 403
    assert any(x["id"] == rid for x in client.get("/review/corrections", headers=ADMIN).json()["requests"])
    assert client.patch(f"/review/corrections/{rid}", json={"status": "rejected"}, headers=ADMIN).json()["status"] == "rejected"
    with db.connect() as conn:
        conn.execute("DELETE FROM correction_requests WHERE id = %s", (rid,))


# ---------------------------------------------------------------- live checks, Dec 22 2026 (data read in Kurian's Chrome)
# Real records copied from the live feeds on 2026-12-22 (only the fields the adapters read). Not stored by these tests.
# post_url is the leak-site address; the real value is replaced here so no leak-site address is ever published.
LIVE_RWLIVE = [
    {"post_title": "mfrc.org", "group_name": "safepay", "published": "2026-12-22T19:12:19.087780+00:00",
     "discovered": "2026-12-22T20:07:08.816600+00:00", "activity": "Professional Services", "country": "CA",
     "website": "mfrc.org", "post_url": "http://leak-site-address-removed.onion",
     "description": "", "data_size": None, "ransom": None},
    {"post_title": "Rocky View County", "group_name": "Barracuda", "published": "2026-12-20T13:51:44.569500+00:00",
     "discovered": "2026-12-20T13:51:57.905543+00:00", "activity": "Government & Defense", "country": "CA",
     "website": "rockyview.ca", "post_url": "http://leak-site-address-removed.onion",
     "description": "", "data_size": None, "ransom": None},
]
LIVE_RANSOMFEED = [
    {"id": "41106", "date": "2026-12-22 12:30:15", "victim": "Trevali", "gang": "thegentlemen", "country": "Canada",
     "website": "trevali.com", "city": "", "region": "", "work_sector": ""},
]
# HIBP catalogue, live values for the hand-picked breaches (Name, BreachDate, AddedDate, PwnCount)
LIVE_HIBP = [("Bell2017", "2017-05-15", "2017-05-16", 2231256), ("CanadaGoose", "2025-07-04", "2026-02-17", 581877),
             ("CanadaLife", "2026-04-20", "2026-05-13", 237810), ("CanadianTire", "2025-10-02", "2026-02-25", 38306562)]
# Who Lost My Data: the 4 entries (of 70 on the live page) whose org + date match a seed breach, and 3 that must not
LIVE_WLMD_MATCH = [("Government of Alberta", "2026-12-16"), ("Canada Life", "2026-04-20"),
                   ("Canadian Tire, SportChek, Mark's and Party City", "2025-10-14"), ("Bell (2017)", "2017-05-15")]
LIVE_WLMD_NO_MATCH = [("Bell (2018)", "2018-01-23"), ("Bell and Virgin Plus", "2026-11-23"), ("Interac", "2026-12-05")]


def _patched(fn, payload):
    g = fn.__globals__
    orig = g["_get_json"]
    g["_get_json"] = lambda url, headers=None: payload
    try:
        return fn()
    finally:
        g["_get_json"] = orig


def test_live_ransomware_live_mapping():
    rows = _patched(sources.fetch_ransomware_live, LIVE_RWLIVE)["rows"]
    assert len(rows) == 2
    r = rows[0]
    assert (r["org_name"], r["threat_actor"], r["status"]) == ("mfrc.org", "safepay", "claimed")
    assert r["breach_date"] is None and r["disclosed_date"] == "2026-12-22"   # post date, not an attack date
    assert all(".onion" not in u for _, u, _ in r["sources"])                # leak-site links never kept


def test_live_ransomfeed_mapping():
    r = _patched(sources.fetch_ransomfeed, LIVE_RANSOMFEED)["rows"][0]
    assert (r["org_name"], r["threat_actor"], r["disclosed_date"]) == ("Trevali", "thegentlemen", "2026-12-22")
    assert r["sources"][0][1] == "https://ransomfeed.it/?id=41106"


def test_live_hibp_counts_match_seed(client):
    for name, _, _, count in LIVE_HIBP:
        with db.connect() as conn:
            row = conn.execute("SELECT affected_count FROM breaches WHERE dedupe_key = %s", (f"hibp:{name}",)).fetchone()
        assert row["affected_count"] == count, name


def test_live_wlmd_entries_merge_with_seed(client):
    with db.connect() as conn:
        for org, d in LIVE_WLMD_MATCH:
            assert db.find_match(conn, org, d) is not None, org
        for org, d in LIVE_WLMD_NO_MATCH:
            assert db.find_match(conn, org, d) is None, org


LIVE_WLMD_SKELETON = """<html><body><main><h2><span>17 December 2026</span></h2><ul>
<li><h3><a href="/breach/ca-endy-yotpo-2026/">Endy (through Yotpo)</a></h3><p>Site summary</p>
<p><a href="https://mobilesyrup.com/">MobileSyrup<svg><path></path></svg></a></p></li>
<li><h3><a href="/breach/ca-casper-yotpo-2026/">Casper (through Yotpo)</a></h3><p>Site summary</p>
<p><a href="https://mobilesyrup.com/">MobileSyrup<svg></svg></a></p></li></ul>
<h2><span>December 2026</span></h2><ul><li><h3><a href="/breach/ca-willful-2026/">Willful</a></h3></li></ul>
</main></body></html>"""


def test_live_wlmd_markup():
    # The live page's real tag structure (h2>span date, ul>li>h3>a, p>a with svg); report paths shortened to hosts.
    e = sources.parse_wlmd(LIVE_WLMD_SKELETON, config.WHO_LOST_MY_DATA_URL)
    assert [x["org"] for x in e] == ["Endy (through Yotpo)", "Casper (through Yotpo)", "Willful"]
    assert e[0]["date"] == "2026-12-17" and e[0]["links"][0][1] == "MobileSyrup"
    assert (e[2]["date"], e[2]["precision"]) == ("2026-12-01", "month")


# RansomLook, live Dec 22 2026: posts in /api/posts/2026/12 (1,795 posts; fields post_title, discovered, description,
# link, magnet, screen, private, misp_uuid, group_name). These two match RansomFeed claims (group spelled differently).
LIVE_RANSOMLOOK = [{"post_title": "Trevali", "group_name": "the gentlemen", "discovered": "2026-12-22 12:30:15.844429"},
                   {"post_title": "Lean Industries", "group_name": "the gentlemen", "discovered": "2026-12-22 12:30:01.983320"}]


def test_live_ransomlook_crosscheck_only(client):
    claim = _patched(sources.fetch_ransomfeed, LIVE_RANSOMFEED)          # real RansomFeed claim: Trevali
    look = _patched(sources.fetch_ransomlook, LIVE_RANSOMLOOK)
    assert look["rows"] == [] and "claim:trevali:thegentlemen" in look["crosscheck"]
    with db.connect() as conn:
        before = conn.execute("SELECT count(*) AS n FROM breaches").fetchone()["n"]
        poller._store(conn, "ransomfeed", claim)
        poller._store(conn, "ransomlook", look)
        row = conn.execute("SELECT id, also_seen_in, raw FROM breaches WHERE dedupe_key = 'claim:trevali:thegentlemen'").fetchone()
        assert "ransomlook" in row["also_seen_in"]
        assert conn.execute("SELECT count(*) AS n FROM breaches").fetchone()["n"] == before + 1   # Lean Industries not added
        srcs = conn.execute("SELECT url FROM sources WHERE breach_id = %s", (row["id"],)).fetchall()
        assert all(".onion" not in s["url"] and "magnet:" not in s["url"] for s in srcs)
        conn.rollback()


def test_review_fixes_v027(client):
    # Alberta figure is labelled as the province's estimate
    assert by_slug(client, "government-of-alberta-2026")["count_label"] == "350,000 people (estimate)"
    # odd or too-large ids and bad slugs give 404, not 500
    for bad in ("99999999999999999999", "\u0661\u0662", "../etc", "A B"):
        assert client.get(f"/breaches/{bad}").status_code == 404, bad
    # only https links are ever stored
    assert db.safe_link("https://www.cbc.ca/news/x") and not db.safe_link("http://www.cbc.ca/news/x")
    assert not db.safe_link("https://abc.onion/x") and not db.safe_link("magnet:?xt=urn:btih:abc")
    assert not db.safe_link("https://example.com/file.torrent")
    # name matching: same first word required for a prefix match; empty names never key a claim
    with db.connect() as conn:
        assert db.find_match(conn, "Bell (2017)", "2017-05-15") is not None
        assert db.find_match(conn, "Bellwether", "2017-05-15") is None
    assert sources._claim_row("(\u4e2d\u6587)", "group", "ransomfeed", None, "2026-12-22", None,
                              "https://ransomfeed.it", "RansomFeed") is None
    # pins only for confirmed breaches
    feats = client.get("/breaches/geojson").json()["features"]
    assert feats and all(f["properties"]["status"] == "confirmed" for f in feats)
    assert {"Bell", "FairVoteCanada", "GolfCanada", "SchoolDistrict42", "ShopperPlus"} <= config.KNOWN_CANADIAN_HIBP


def test_zz_full_poll_last(client):
    # Runs last (pytest keeps file order): it polls every feed for real, so on a machine that can reach them it
    # adds live rows, which must not leak into the earlier tests. Unreachable feeds must add nothing.
    with db.connect() as conn:
        before = conn.execute("SELECT count(*) AS n FROM breaches").fetchone()["n"]
    assert client.post("/admin/poll").status_code == 403
    results = {r["feed"]: r for r in client.post("/admin/poll", params={"force": "true"}, headers=ADMIN).json()["results"]}
    for f in ("hibp", "ransomware_live", "ransomfeed", "who_lost_my_data", "ransomlook"):
        assert results[f]["status"] in ("ok", "unavailable"), results[f]
    assert results["incident_watch_canada"]["status"] == "not_configured"
    if all(results[f]["status"] == "unavailable" for f in ("hibp", "ransomware_live", "ransomfeed", "who_lost_my_data")):
        with db.connect() as conn:
            assert conn.execute("SELECT count(*) AS n FROM breaches").fetchone()["n"] == before
    # second poll within 30 minutes is skipped, not sent
    again = {r["feed"]: r for r in client.post("/admin/poll", headers=ADMIN).json()["results"]}
    assert again["ransomware_live"]["status"] == "skipped"
