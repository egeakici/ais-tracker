"""Close active voyages with no recent positions."""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings


def close_inactive_voyages(database_url: str, timeout_minutes: int) -> int:
    """Close voyages whose latest position is older than timeout_minutes."""

    query = """
    WITH latest AS (
        SELECT DISTINCT ON (p.voyage_id)
            p.voyage_id,
            p.recorded_at,
            p.lat,
            p.lon,
            p.sog
        FROM positions p
        WHERE p.voyage_id IS NOT NULL
        ORDER BY p.voyage_id, p.recorded_at DESC
    ),
    stale AS (
        SELECT v.voyage_id, latest.recorded_at, latest.lat, latest.lon
        FROM voyages v
        JOIN latest ON latest.voyage_id = v.voyage_id
        WHERE v.is_active = TRUE
          AND latest.recorded_at < NOW() - (%s || ' minutes')::interval
    ),
    aggregates AS (
        SELECT
            p.voyage_id,
            EXTRACT(EPOCH FROM (MAX(p.recorded_at) - MIN(p.recorded_at))) / 3600 AS duration_hours,
            ST_Length(ST_MakeLine(p.position_geog::geometry ORDER BY p.recorded_at)::geography) / 1000
                AS total_distance_km,
            AVG(p.sog) FILTER (WHERE p.sog >= 0 AND p.sog <= 40) AS avg_speed_knots,
            MAX(p.sog) FILTER (WHERE p.sog >= 0 AND p.sog <= 40) AS max_speed_knots
        FROM positions p
        JOIN stale ON stale.voyage_id = p.voyage_id
        GROUP BY p.voyage_id
    )
    UPDATE voyages v
    SET exited_at = stale.recorded_at,
        exit_lat = stale.lat,
        exit_lon = stale.lon,
        is_active = FALSE,
        duration_hours = aggregates.duration_hours,
        total_distance_km = aggregates.total_distance_km,
        avg_speed_knots = aggregates.avg_speed_knots,
        max_speed_knots = aggregates.max_speed_knots,
        updated_at = NOW()
    FROM stale
    JOIN aggregates ON aggregates.voyage_id = stale.voyage_id
    WHERE v.voyage_id = stale.voyage_id
    RETURNING v.voyage_id
    """
    with psycopg2.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (timeout_minutes,))
            closed = cur.fetchall()
            conn.commit()
    return len(closed)


def main() -> int:
    """Close stale active voyages and print the number closed."""

    settings = load_settings()
    closed_count = close_inactive_voyages(settings.database_url, settings.voyage_timeout_minutes)
    print(f"Closed {closed_count} inactive voyages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
