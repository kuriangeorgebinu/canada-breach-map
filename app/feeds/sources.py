"""Feed adapters. Each fetches one real source and maps it to breach rows (metadata only).

Rules: real data only. If a source can't be reached, returns an HTTP error, or sends something we can't recognise,
the adapter raises FeedUnavailable and the poller marks the feed 'unavailable'. Adapters never fill gaps: missing
counts, dates or locations stay NULL. Each adapter returns {"rows": [...], "candidates": [...]}.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

from .. import config
from ..classify import norm_org


class FeedUnavailable(Exception):
    pass


class FeedNotConfigured(Exception):
    pass


def _get(url: str, accept: str, extra_headers: dict | None = None) -> httpx.Response:
    headers = {"User-Agent": config.USER_AGENT, "Accept": accept, **(extra_headers or {})}
    try:
        r = httpx.get(url, timeout=config.HTTP_TIMEOUT, follow_redirects=True, headers=headers)
    except httpx.HTTPError as exc:
        raise FeedUnavailable(f"request failed: {exc.__class__.__name__}: {exc}") from exc
    if r.status_code != 200:
        raise FeedUnavailable(f"HTTP {r.status_code} from {url}")
    return r


def _get_json(url: str, extra_headers: dict | None = None):
    r = _get(url, "application/json", extra_headers)
    try:
        return r.json()
    except ValueError as exc:
        raise FeedUnavailable(f"response from {url} was not JSON") from exc


def _date(value) -> str | None:
    """'YYYY-MM-DD...' -> 'YYYY-MM-DD', else None (never guesses)."""
    if not value or not isinstance(value, str):
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", value.strip())
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1)).isoformat()
    except ValueError:
        return None


def _first(d: dict, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, "", []):
            return v
    return None


# ---------------------------------------------------------------- Have I Been Pwned (public breach catalogue)
HIBP_URL = "https://haveibeenpwned.com/api/v3/breaches"


def canadian_hint(b: dict) -> str | None:
    """A hint only (Nova, Dec 22): flags a breach for review; never adds it to the map by itself."""
    if (b.get("Domain") or "").lower().endswith(".ca"):
        return "domain ends in .ca"
    if re.search(r"\bcanad", b.get("Title") or "", re.I):
        return "title mentions Canada"
    return None


def fetch_hibp() -> dict:
    data = _get_json(HIBP_URL)
    if not isinstance(data, list):
        raise FeedUnavailable("HIBP response was not a list of breaches")
    rows, candidates = [], []
    for b in data:
        if not isinstance(b, dict) or not b.get("Name") or b.get("IsFabricated") or b.get("IsSpamList"):
            continue
        name = b["Name"]
        if name not in config.KNOWN_CANADIAN_HIBP:
            hint = canadian_hint(b)
            if hint:
                candidates.append({"name": name, "title": b.get("Title"), "domain": b.get("Domain"),
                                   "pwn_count": b.get("PwnCount"), "hint": hint})
            continue
        count = b.get("PwnCount") if isinstance(b.get("PwnCount"), int) else None
        verified = bool(b.get("IsVerified"))
        rows.append({
            "dedupe_key": f"hibp:{name}",
            "org_name": b.get("Title") or name,
            "title": b.get("Title"),
            "kind": "data_breach",
            "status": "confirmed",
            "breach_date": _date(b.get("BreachDate")),
            "disclosed_date": _date(b.get("AddedDate")),
            "affected_count": count,
            "count_unit": "email_addresses" if count is not None else None,
            "count_note": ((f"HIBP: {count:,} email addresses" if count is not None else "HIBP")
                           + ("" if verified else "; HIBP has not verified this breach")),
            "data_classes": b.get("DataClasses") or None,
            "source_feed": "hibp",
            "review_state": "approved" if verified else "pending",   # hand-picked; unverified ones go to review
            "sources": [("hibp", f"https://haveibeenpwned.com/Breach/{name}", "Have I Been Pwned")],
            "raw": {k: b.get(k) for k in ("Name", "Title", "Domain", "BreachDate", "AddedDate", "ModifiedDate",
                                          "PwnCount", "DataClasses", "IsVerified", "IsSensitive")},
        })
    return {"rows": rows, "candidates": candidates}


# ---------------------------------------------------------------- Ransomware.live (free v2 API; optional PRO key)
RWLIVE_URL = "https://api.ransomware.live/v2/countryvictims/CA"          # free API, no key
# PRO API (free key, 500,000 calls/month). From its swagger.json (Dec 22, 2026): GET /victims/ needs at least one
# filter (country, year, month...); auth header X-API-KEY.
RWLIVE_PRO_URL = "https://api-pro.ransomware.live/victims/?country=CA"


def fetch_ransomware_live() -> dict:
    if config.RANSOMWARE_LIVE_API_KEY:
        data = _get_json(RWLIVE_PRO_URL, {"X-API-KEY": config.RANSOMWARE_LIVE_API_KEY})
    else:
        data = _get_json(RWLIVE_URL)
    if isinstance(data, dict):                       # some endpoints wrap results
        data = _first(data, "victims", "data", "results")
    if not isinstance(data, list):
        raise FeedUnavailable("Ransomware.live response was not a list of victims")
    rows = []
    for v in data:
        if not isinstance(v, dict):
            continue
        victim = _first(v, "victim", "post_title", "name")
        group = _first(v, "group", "group_name")
        country = str(_first(v, "country") or "").upper()
        if not victim or country not in ("CA", "CANADA"):
            continue
        # Live fields (checked Dec 22, 2026): post_title, group_name, published (leak-site post time), discovered,
        # activity, website, post_url (the leak site itself - never stored or linked), description, data_size, ransom.
        link = _first(v, "url", "permalink")
        if not (isinstance(link, str) and link.startswith("https://") and ".onion" not in link):
            link = "https://www.ransomware.live"
        rows.append(_claim_row(victim, group, "ransomware_live",
                               attack=_first(v, "attackdate", "attack_date"),   # attack date only if given
                               discovered=_first(v, "published", "discovered"),
                               sector=_first(v, "activity", "sector"),
                               source_url=link, label="Ransomware.live"))
    return {"rows": [r for r in rows if r], "candidates": []}


# ---------------------------------------------------------------- RansomFeed (api.ransomfeed.it, CC BY 4.0)
RANSOMFEED_URL = "https://api.ransomfeed.it/country/Canada"


def fetch_ransomfeed() -> dict:
    data = _get_json(RANSOMFEED_URL)
    if isinstance(data, dict):
        data = _first(data, "data", "results", "claims")
    if not isinstance(data, list):
        raise FeedUnavailable("RansomFeed response was not a list of claims")
    rows = []
    for c in data:
        if not isinstance(c, dict):
            continue
        victim = _first(c, "victim")
        country = str(_first(c, "country") or "").strip().lower()
        if not victim or country not in ("canada", "ca"):
            continue
        # Live fields (checked Dec 22, 2026): id, date (claim post time), victim, gang, country, website,
        # work_sector, city, region, description, ... The endpoint returns the latest 100 claims only.
        rows.append(_claim_row(victim, _first(c, "gang", "group"), "ransomfeed",
                               attack=None, discovered=_first(c, "date"),
                               sector=_first(c, "work_sector", "sector"),
                               source_url=f"https://ransomfeed.it/?id={c['id']}" if c.get("id") else "https://ransomfeed.it",
                               label="RansomFeed"))
    return {"rows": [r for r in rows if r], "candidates": []}


def _claim_row(victim, group, feed, attack, discovered, sector, source_url, label) -> dict | None:
    # Same victim + group from both ransomware feeds merge into one row (shared key). Labelled as a claim.
    if not norm_org(victim):                       # e.g. a non-Latin or fully bracketed name: can't key it safely
        return None
    return {
        "dedupe_key": f"claim:{norm_org(victim)}:{norm_org(group or '')}",
        "org_name": victim.strip(),
        "title": f"Ransomware claim by {group}" if group else "Ransomware claim",
        "kind": "ransomware_claim",
        "status": "claimed",                       # shown as "Claimed by ransomware group, unverified"
        "breach_date": _date(attack),
        "disclosed_date": _date(discovered),
        "affected_count": None,                    # leak sites rarely state counts; never estimated
        "count_note": "Posted on a ransomware leak site; not confirmed by the organisation",
        "sector": sector,
        "threat_actor": group,
        "source_feed": feed,
        "review_state": "approved",                # shown, labelled unverified (Nova, Dec 22); located at review
        "sources": [(feed, source_url, label)],
        # Only the facts we use are kept; the provider's record is not stored or re-served.
        "raw": {"victim": victim, "group": group, "attack": attack, "discovered": discovered, "sector": sector},
    }


# ---------------------------------------------------------------- Who Lost My Data? (public HTML list)
_MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], 1)}


def parse_human_date(text: str) -> tuple[str | None, str | None, str | None]:
    """'17 December 2026' / 'December 17, 2026' -> ('2026-12-17', text, 'day');
    'December 2026' -> ('2026-12-01', text, 'month'): stored as the 1st with precision 'month', never shown as a day.
    Anything else -> (None, None, None)."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    m = re.fullmatch(r"(\d{1,2}) ([A-Za-z]+),? (\d{4})", t) or None
    if m and m.group(2).lower() in _MONTHS:
        d, mon, y = int(m.group(1)), _MONTHS[m.group(2).lower()], int(m.group(3))
    else:
        m = re.fullmatch(r"([A-Za-z]+) (\d{1,2}),? (\d{4})", t)
        if m and m.group(1).lower() in _MONTHS:
            d, mon, y = int(m.group(2)), _MONTHS[m.group(1).lower()], int(m.group(3))
        else:
            m = re.fullmatch(r"([A-Za-z]+) (\d{4})", t)
            if m and m.group(1).lower() in _MONTHS:
                return date(int(m.group(2)), _MONTHS[m.group(1).lower()], 1).isoformat(), t, "month"
            return None, None, None
    try:
        return date(y, mon, d).isoformat(), t, "day"
    except ValueError:
        return None, None, None


class _Tokens(HTMLParser):
    """Flattens the page into headings, links and text blocks, skipping nav/header/footer/script/style."""
    SKIP = {"nav", "header", "footer", "script", "style", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.heading, self.link, self.buf = [], 0, None, None, []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if self.skip:
            return
        a = dict(attrs)
        if re.fullmatch(r"h[1-6]", tag):
            self._flush()
            self.heading = {"level": int(tag[1]), "text": "", "href": None}
        elif tag == "a":
            self.link = {"href": a.get("href"), "text": ""}
        elif tag == "time" and a.get("datetime"):
            self.out.append(("time", a["datetime"]))
        elif tag in ("p", "li", "div", "br"):
            self._flush()

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "a" and self.link is not None:
            if self.heading is not None:
                self.heading["href"] = self.heading["href"] or self.link["href"]
            elif self.link["href"]:
                self.out.append(("a", self.link["href"], self.link["text"].strip()))
            self.link = None
        elif re.fullmatch(r"h[1-6]", tag) and self.heading is not None:
            self.heading["text"] = re.sub(r"\s+", " ", self.heading["text"]).strip()
            self.out.append(("h", self.heading))
            self.heading = None
        elif tag in ("p", "li", "div"):
            self._flush()

    def handle_data(self, data):
        if self.skip:
            return
        if self.heading is not None:
            self.heading["text"] += data
        else:
            self.buf.append(data)
        if self.link is not None:
            self.link["text"] += data

    def _flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if text:
            self.out.append(("text", text))
        self.buf = []


def parse_wlmd(html: str, base_url: str) -> list[dict]:
    """Entries: organisation heading (links to the site's breach page), under a date heading, followed by links to
    original reports. Returns org, date, and source links only; the site's summaries are not copied."""
    p = _Tokens()
    p.feed(html)
    p.close()
    host = urlparse(base_url).netloc.lower()
    entries, cur_date, cur_date_text, cur_prec, cur = [], None, None, None, None
    for tok in p.out:
        if tok[0] == "h":
            h = tok[1]
            d, dtext, prec = parse_human_date(h["text"])
            if dtext:                               # a date heading
                cur_date, cur_date_text, cur_prec, cur = d, dtext, prec, None
                continue
            href = urljoin(base_url, h["href"]) if h["href"] else None
            own_page = href and urlparse(href).netloc.lower() == host and href.rstrip("/") != base_url.rstrip("/")
            if own_page and h["text"]:
                cur = {"org": h["text"], "date": cur_date, "date_text": cur_date_text, "precision": cur_prec,
                       "page": href, "links": []}
                entries.append(cur)
            else:
                cur = None                          # some other section heading
        elif tok[0] == "time" and cur is not None and not cur["date"]:
            cur["date"], cur["precision"] = _date(tok[1]), "day"
        elif tok[0] == "text" and cur is not None and not cur["date"]:
            m = re.search(r"\b(\d{1,2} [A-Z][a-z]+ \d{4}|[A-Z][a-z]+ \d{1,2},? \d{4})\b", tok[1])
            if m:
                cur["date"], cur["date_text"], cur["precision"] = parse_human_date(m.group(1))
        elif tok[0] == "a" and cur is not None:
            href = urljoin(base_url, tok[1])
            netloc = urlparse(href).netloc.lower()
            if href.startswith("http") and netloc and netloc != host and href not in [l[0] for l in cur["links"]]:
                cur["links"].append((href, tok[2] or netloc))
    return entries


def fetch_who_lost_my_data() -> dict:
    url = config.WHO_LOST_MY_DATA_URL
    if not url:
        raise FeedNotConfigured("WHO_LOST_MY_DATA_URL not set")
    entries = parse_wlmd(_get(url, "text/html").text, url)
    if not entries:
        raise FeedUnavailable("Who Lost My Data page layout not recognised: 0 entries parsed (nothing stored)")
    rows = []
    for e in entries:
        sources = [("who_lost_my_data", e["page"], "Who Lost My Data?")]
        sources += [(label, href, label) for href, label in e["links"]]
        rows.append({
            "dedupe_key": f"wlmd:{norm_org(e['org'])}:{e['date'] or 'nodate'}",
            "org_name": e["org"],
            "title": None,
            "kind": "data_breach",
            "status": "confirmed",               # listed from company notices and news reports
            "disclosed_date": e["date"],         # the date the site lists the report under
            "date_precision": e["precision"] or "day",
            "affected_count": None,              # the site gives no counts; never estimated
            "source_feed": "who_lost_my_data",
            "review_state": "pending",           # needs HQ location and our own summary at review
            "sources": sources,
            "raw": {"org": e["org"], "date_text": e["date_text"], "page": e["page"],
                    "report_links": [h for h, _ in e["links"]]},
        })
    return {"rows": rows, "candidates": []}


# ---------------------------------------------------------------- RansomLook (cross-check only, CC BY 4.0)
RANSOMLOOK_POSTS = "https://www.ransomlook.io/api/posts/{year}/{month:02d}"


def fetch_ransomlook(today: date | None = None) -> dict:
    """Cross-check only (Nova, Dec 22). RansomLook posts have no country field, so they never add a victim; they only
    mark a claim we already have (same victim + group) as also seen on RansomLook. Only post_title, group_name and
    discovered are read; 'link' (leak site), 'magnet' (stolen-file download) and 'screen' are never read or stored."""
    today = today or date.today()
    months = [(today.year, today.month), (today.year - (today.month == 1), 12 if today.month == 1 else today.month - 1)]
    keys = {}
    for y, m in months:
        data = _get_json(RANSOMLOOK_POSTS.format(year=y, month=m))
        if not isinstance(data, list):
            raise FeedUnavailable("RansomLook response was not a list of posts")
        for p in data:
            if isinstance(p, dict) and p.get("post_title") and p.get("group_name"):
                key = f"claim:{norm_org(p['post_title'])}:{norm_org(p['group_name'])}"
                keys.setdefault(key, {"group": p["group_name"], "discovered": _date(p.get("discovered"))})
    return {"rows": [], "candidates": [], "crosscheck": keys}


# ---------------------------------------------------------------- Incident Watch Canada (registered, not polled)
def fetch_incident_watch_canada() -> dict:
    # Its robots.txt (checked Dec 22, 2026) closes its data file (/assets/data/) and RSS feeds to all crawlers,
    # and AI crawlers may read only the pages about the site, so we don't poll it. It aggregates RansomFeed and Ransomware.live
    # (which we poll directly) plus RansomLook. Polling waits on the site's permission or a published API.
    raise FeedNotConfigured("Not polled: incidents.hack-canada.ca closes its data file and feeds to crawlers (robots.txt). "
                            "Registered as a source for credit and manual corroboration only.")


ADAPTERS = {
    "hibp": fetch_hibp,
    "ransomware_live": fetch_ransomware_live,
    "ransomfeed": fetch_ransomfeed,
    "who_lost_my_data": fetch_who_lost_my_data,
    "ransomlook": fetch_ransomlook,
    "incident_watch_canada": fetch_incident_watch_canada,
}
# Feeds whose rows are matched to existing breaches by name + date window before inserting.
MATCH_BY_NAME = {"who_lost_my_data"}
