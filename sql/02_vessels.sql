CREATE TABLE IF NOT EXISTS vessels (
    mmsi            BIGINT       PRIMARY KEY,
    imo             INTEGER      UNIQUE,
    name            TEXT,
    callsign        TEXT,
    ship_type       SMALLINT,
    ship_type_text  TEXT,
    is_target_type  BOOLEAN,
    length_m        SMALLINT,
    width_m         SMALLINT,
    flag_country    CHAR(2),
    first_seen_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    last_seen_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    last_updated_at TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_vessels_imo ON vessels(imo) WHERE imo IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_vessels_ship_type ON vessels(ship_type);
CREATE INDEX IF NOT EXISTS idx_vessels_last_seen ON vessels(last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_vessels_is_target_type ON vessels(is_target_type);
