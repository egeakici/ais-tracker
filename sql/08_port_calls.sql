CREATE TABLE IF NOT EXISTS port_calls (
    call_id         BIGSERIAL PRIMARY KEY,
    voyage_id       BIGINT REFERENCES voyages(voyage_id),
    port_id         INTEGER REFERENCES ports(port_id),
    arrival_at      TIMESTAMPTZ NOT NULL,
    departure_at    TIMESTAMPTZ NOT NULL,
    duration_hours  NUMERIC GENERATED ALWAYS AS
                    (EXTRACT(EPOCH FROM (departure_at - arrival_at))/3600) STORED
);

CREATE INDEX IF NOT EXISTS idx_port_calls_voyage ON port_calls(voyage_id);
CREATE INDEX IF NOT EXISTS idx_port_calls_port ON port_calls(port_id);
CREATE INDEX IF NOT EXISTS idx_port_calls_arrival ON port_calls(arrival_at DESC);
