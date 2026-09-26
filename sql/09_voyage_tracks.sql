CREATE TABLE IF NOT EXISTS voyage_tracks (
    voyage_id           BIGINT REFERENCES voyages(voyage_id),
    segment_id          INTEGER,
    is_interpolated     BOOLEAN NOT NULL,
    interpolation_confidence TEXT,
    segment_geom        GEOGRAPHY(LINESTRING, 4326),
    start_at            TIMESTAMPTZ,
    end_at              TIMESTAMPTZ,
    PRIMARY KEY (voyage_id, segment_id)
);

CREATE INDEX IF NOT EXISTS idx_voyage_tracks_geom ON voyage_tracks USING GIST (segment_geom);
