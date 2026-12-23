-- Canada Breach Map: PostgreSQL + PostGIS schema (v0.2, aligned to Linda's plan v2).
-- Every row comes from a real source: a polled feed or a hand-curated seed entry with a citation URL.
-- Metadata only: no breached records, no raw dumps, never any individual's data.
CREATE EXTENSION IF NOT EXISTS postgis;

-- One row per data source. status tells the map whether a feed is live; a failed poll never adds rows.
CREATE TABLE IF NOT EXISTS feeds (
    name           TEXT PRIMARY KEY,            -- seed | hibp | ransomware_live | ransomfeed | who_lost_my_data | incident_watch_canada
    title          TEXT NOT NULL,
    url            TEXT,                        -- endpoint polled
    terms_url      TEXT,                        -- terms / licence page, recorded before ingest
    licence        TEXT,
    attribution    TEXT,                        -- credit line the frontend must show, with a link
    status         TEXT NOT NULL DEFAULT 'never_polled'
                   CHECK (status IN ('ok', 'unavailable', 'not_configured', 'never_polled', 'skipped')),
    last_attempt   TIMESTAMPTZ,
    last_success   TIMESTAMPTZ,
    last_error     TEXT,
    items_last_run INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS breaches (
    id                 BIGSERIAL PRIMARY KEY,
    dedupe_key         TEXT NOT NULL UNIQUE,    -- hibp:<Name>, claim:<victim>:<group>, wlmd:<org>:<date>, seed:<slug>
    slug               TEXT UNIQUE,
    org_name           TEXT NOT NULL,
    org_norm           TEXT NOT NULL,           -- normalised name, for de-duplication across feeds
    title              TEXT,
    summary            TEXT,                    -- in our own words, written at review; never copied from a source
    kind               TEXT NOT NULL CHECK (kind IN ('data_breach', 'ransomware_claim')),
    status             TEXT NOT NULL CHECK (status IN ('confirmed', 'claimed')),
    breach_date        DATE,
    disclosed_date     DATE,
    date_precision     TEXT NOT NULL DEFAULT 'day' CHECK (date_precision IN ('day', 'month')),  -- 'month': only month known (stored as the 1st)
    affected_count     BIGINT,                  -- NULL when no source gives a count (never estimated)
    count_unit         TEXT CHECK (count_unit IN ('people', 'email_addresses', 'records')),
    count_is_estimate  BOOLEAN NOT NULL DEFAULT false,      -- the source itself calls the figure an estimate
    count_note         TEXT,                    -- other figures and who reported them
    data_classes       TEXT[],
    filter_groups      TEXT[],                  -- passwords | government_id_sin | payment_cards | health | contact_address | date_of_birth
    sector             TEXT,
    threat_actor       TEXT,
    hq_city            TEXT,
    province           TEXT,                    -- two-letter code
    location           GEOGRAPHY(Point, 4326),  -- company HQ city; NULL until entered at review
    location_precision TEXT NOT NULL DEFAULT 'none'
                       CHECK (location_precision IN ('hq_city_approximate', 'province', 'none')),
    source_feed        TEXT NOT NULL REFERENCES feeds(name),
    also_seen_in       TEXT[] NOT NULL DEFAULT '{}',
    review_state       TEXT NOT NULL DEFAULT 'pending' CHECK (review_state IN ('pending', 'approved', 'rejected')),
    raw                JSONB,                   -- source metadata as received (audit only; never served by the API)
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Columns added after the first local runs (safe to re-run on an existing database).
ALTER TABLE breaches ADD COLUMN IF NOT EXISTS date_precision TEXT NOT NULL DEFAULT 'day';
ALTER TABLE breaches ADD COLUMN IF NOT EXISTS count_is_estimate BOOLEAN NOT NULL DEFAULT false;

CREATE INDEX IF NOT EXISTS breaches_location_gix ON breaches USING GIST (location);
CREATE INDEX IF NOT EXISTS breaches_date_idx ON breaches (breach_date DESC);
CREATE INDEX IF NOT EXISTS breaches_org_norm_idx ON breaches (org_norm);

-- Every link a breach's facts came from (one breach can have several).
CREATE TABLE IF NOT EXISTS sources (
    id               BIGSERIAL PRIMARY KEY,
    breach_id        BIGINT NOT NULL REFERENCES breaches(id) ON DELETE CASCADE,
    provider         TEXT NOT NULL,             -- feed name, or the outlet for a cited news report
    url              TEXT NOT NULL,
    label            TEXT,
    retrieved_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    licence          TEXT,
    attribution_text TEXT,
    UNIQUE (breach_id, url)
);

-- HIBP breaches that look Canadian (.ca domain or "Canada" in the title) but aren't on the hand-picked list.
-- Hints only: a reviewer adds the name to KNOWN_CANADIAN_HIBP; nothing here reaches the map.
CREATE TABLE IF NOT EXISTS hibp_candidates (
    name        TEXT PRIMARY KEY,
    title       TEXT,
    domain      TEXT,
    pwn_count   BIGINT,
    hint        TEXT,
    first_seen  TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen   TIMESTAMPTZ NOT NULL DEFAULT now(),
    decision    TEXT NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending', 'added', 'rejected'))
);

CREATE TABLE IF NOT EXISTS correction_requests (
    id            BIGSERIAL PRIMARY KEY,
    organisation  TEXT NOT NULL,
    breach_id     BIGINT REFERENCES breaches(id) ON DELETE SET NULL,
    message       TEXT NOT NULL,
    contact_email TEXT,                         -- kept only until the request is resolved, then cleared
    status        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'rejected')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at   TIMESTAMPTZ
);

-- One row per poll attempt (the plan's ingest_run).
CREATE TABLE IF NOT EXISTS ingest_runs (
    id          BIGSERIAL PRIMARY KEY,
    feed        TEXT NOT NULL REFERENCES feeds(name),
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    status      TEXT,
    items_seen  INTEGER,
    new_items   INTEGER,
    changed     INTEGER,
    error       TEXT
);
