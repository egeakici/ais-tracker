CREATE TABLE IF NOT EXISTS vessel_identity_changes (
    change_id       BIGSERIAL    PRIMARY KEY,
    imo             INTEGER      NOT NULL,
    old_mmsi        BIGINT       NOT NULL,
    new_mmsi        BIGINT       NOT NULL,
    detected_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_identity_changes_imo ON vessel_identity_changes(imo);
