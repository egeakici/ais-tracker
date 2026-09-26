CREATE TABLE IF NOT EXISTS voyages (
    voyage_id              BIGSERIAL    PRIMARY KEY,
    mmsi                   BIGINT       NOT NULL REFERENCES vessels(mmsi),
    entered_at             TIMESTAMPTZ  NOT NULL,
    exited_at              TIMESTAMPTZ,
    entry_lat              DOUBLE PRECISION NOT NULL,
    entry_lon              DOUBLE PRECISION NOT NULL,
    exit_lat               DOUBLE PRECISION,
    exit_lon               DOUBLE PRECISION,
    is_active              BOOLEAN      NOT NULL DEFAULT TRUE,
    declared_destination   TEXT,
    declared_eta           TIMESTAMPTZ,
    reported_draft_m       NUMERIC(5,2),
    position_count         INTEGER      NOT NULL DEFAULT 0,
    duration_hours         NUMERIC(12,3),
    total_distance_km      NUMERIC(12,3),
    avg_speed_knots        NUMERIC(8,3),
    max_speed_knots        NUMERIC(8,3),
    created_at             TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at             TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_voyages_mmsi ON voyages(mmsi);
CREATE INDEX IF NOT EXISTS idx_voyages_active ON voyages(mmsi, voyage_id) WHERE is_active = TRUE;
CREATE INDEX IF NOT EXISTS idx_voyages_entered_at ON voyages(entered_at DESC);
CREATE INDEX IF NOT EXISTS idx_voyages_exited_at ON voyages(exited_at DESC) WHERE exited_at IS NOT NULL;
