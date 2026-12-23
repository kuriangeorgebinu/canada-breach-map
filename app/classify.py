"""Shared helpers: data-class -> filter-group map (the plan's data_class_map), name normalising, labels."""
from __future__ import annotations

import re

FILTER_GROUPS = ("passwords", "government_id_sin", "payment_cards", "health", "contact_address", "date_of_birth")

# Lower-case substrings of source data-class names -> filter group. Unknown classes simply map to no group.
DATA_CLASS_MAP = [
    ("password", "passwords"), ("passcode", "passwords"), ("pin", "passwords"),
    ("social insurance", "government_id_sin"), ("social security", "government_id_sin"), ("sin", "government_id_sin"),
    ("passport", "government_id_sin"), ("driver", "government_id_sin"), ("government issued", "government_id_sin"),
    ("national id", "government_id_sin"),
    ("credit card", "payment_cards"), ("payment card", "payment_cards"), ("card number", "payment_cards"),
    ("bank account", "payment_cards"),
    ("health", "health"), ("medical", "health"), ("prescription", "health"),
    ("email", "contact_address"), ("phone", "contact_address"), ("physical address", "contact_address"),
    ("mailing address", "contact_address"), ("home address", "contact_address"),
    ("date of birth", "date_of_birth"), ("dates of birth", "date_of_birth"),
]


def filter_groups(data_classes: list[str] | None) -> list[str] | None:
    if not data_classes:
        return None
    out = []
    for dc in data_classes:
        words = dc.lower()
        for needle, group in DATA_CLASS_MAP:
            hit = re.search(rf"\b{re.escape(needle)}s?\b", words) if len(needle) <= 3 else needle in words
            if hit and group not in out:
                out.append(group)
    return [g for g in FILTER_GROUPS if g in out] or None


_SUFFIXES = re.compile(r"\b(inc|incorporated|ltd|limited|corp|corporation|co|llc|ltee|ltée)\b\.?", re.I)


def norm_org(name: str) -> str:
    """Normalised organisation name for de-duplication: 'Canadian Tire Corporation' -> 'canadiantire'."""
    s = _SUFFIXES.sub(" ", name or "")
    s = re.sub(r"\(.*?\)", " ", s)              # 'Endy (through Yotpo)' -> 'Endy'
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def first_word(name: str) -> str:
    """Normalised first word of a name: 'Bell (2017)' -> 'bell', 'Bellwether Inc' -> 'bellwether'."""
    s = _SUFFIXES.sub(" ", name or "")
    s = re.sub(r"\(.*?\)", " ", s)
    words = re.findall(r"[a-z0-9]+", s.lower())
    return words[0] if words else ""


def slugify(name: str, suffix: str = "") -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60]
    return f"{s}-{suffix}" if suffix else s


UNIT_WORDS = {"people": "people", "email_addresses": "email addresses", "records": "records"}
STATUS_LABELS = {"confirmed": "Confirmed", "claimed": "Claimed by ransomware group, unverified"}


def count_label(count: int | None, unit: str | None) -> str | None:
    if count is None:
        return None
    return f"{count:,} {UNIT_WORDS.get(unit or '', '')}".strip()
