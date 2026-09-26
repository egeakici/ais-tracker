CREATE TABLE IF NOT EXISTS regions (
    region_id       SERIAL       PRIMARY KEY,
    name            TEXT         NOT NULL UNIQUE,
    description     TEXT,
    boundary        GEOGRAPHY(POLYGON, 4326) NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_regions_boundary ON regions USING GIST (boundary);
