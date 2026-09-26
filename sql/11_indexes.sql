CREATE INDEX IF NOT EXISTS idx_positions_mmsi_recorded_at ON positions(mmsi, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_positions_voyage_recorded_at ON positions(voyage_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_positions_geog ON positions USING GIST (position_geog);
CREATE INDEX IF NOT EXISTS idx_positions_recorded_at ON positions(recorded_at DESC);
