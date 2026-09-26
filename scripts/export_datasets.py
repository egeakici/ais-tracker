"""Export analytical CSV datasets from the AIS database for offline analysis.

PostgreSQL stores its tables as internal binary files inside the data directory
(the PostgreSQL data directory) -- those files are NOT human-readable and must never be
opened directly. The correct way to get data out is to query the running server
and export the result. This script does exactly that using the server-side
`COPY (query) TO STDOUT WITH CSV HEADER` command and writes one CSV per dataset
into the `exports/` folder.

    python scripts/export_datasets.py

Only target vessels (cargo/tanker, AIS ship types 70-89) are included in the
analytical datasets.
"""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings

TARGET = "v.ship_type BETWEEN 70 AND 89"
VALID_SOG = "sog >= 0 AND sog <= 40"
VALID_POSITION_SOG = "p.sog >= 0 AND p.sog <= 40"

# Each dataset: filename -> SELECT query (wrapped in COPY at run time).
DATASETS: dict[str, str] = {
    # 1) Full vessel registry for the target fleet.
    "vessels.csv": f"""
        SELECT mmsi, imo, name, callsign, ship_type, ship_type_text AS type,
               flag_country, length_m, width_m,
               first_seen_at, last_seen_at
        FROM vessels v
        WHERE {TARGET}
        ORDER BY name NULLS LAST
    """,
    # 2) Raw position stream (joined to vessel identity) -- the movement dataset.
    "positions.csv": f"""
        SELECT p.mmsi, v.name, v.ship_type_text AS type, p.voyage_id,
               p.recorded_at, p.lat, p.lon,
               CASE WHEN {VALID_POSITION_SOG} THEN p.sog ELSE NULL END AS sog,
               CASE WHEN p.cog >= 0 AND p.cog < 360 THEN p.cog ELSE NULL END AS cog,
               CASE WHEN p.heading >= 0 AND p.heading < 360 THEN p.heading ELSE NULL END AS heading,
               p.nav_status
        FROM positions p
        JOIN vessels v ON v.mmsi = p.mmsi
        WHERE {TARGET}
        ORDER BY p.mmsi, p.recorded_at
    """,
    # 3) Voyage-level dataset with metrics derived straight from the positions.
    "voyages.csv": f"""
        SELECT vo.voyage_id, vo.mmsi, v.name, v.ship_type_text AS type,
               v.flag_country, vo.entered_at, vo.exited_at, vo.is_active,
               vo.declared_destination, vo.reported_draft_m, vo.position_count,
               agg.first_at, agg.last_at,
               ROUND((EXTRACT(EPOCH FROM (agg.last_at - agg.first_at)) / 3600)::numeric, 2)
                   AS hours_tracked,
               ROUND(agg.track_km::numeric, 2) AS track_km,
               ROUND(agg.avg_sog::numeric, 2) AS avg_sog,
               ROUND(agg.max_sog::numeric, 2) AS max_sog
        FROM voyages vo
        JOIN vessels v ON v.mmsi = vo.mmsi
        LEFT JOIN LATERAL (
            SELECT MIN(recorded_at) AS first_at,
                   MAX(recorded_at) AS last_at,
                   AVG(sog) FILTER (WHERE {VALID_SOG}) AS avg_sog,
                   MAX(sog) FILTER (WHERE {VALID_SOG}) AS max_sog,
                   ST_Length(
                       ST_MakeLine(position_geog::geometry ORDER BY recorded_at)::geography
                   ) / 1000 AS track_km
            FROM positions
            WHERE voyage_id = vo.voyage_id
        ) agg ON TRUE
        WHERE {TARGET}
        ORDER BY vo.position_count DESC
    """,
    # 4) Fleet composition by ship class.
    "fleet_by_type.csv": """
        SELECT ship_type_text AS type, COUNT(*) AS vessels
        FROM vessels
        WHERE is_target_type = TRUE
        GROUP BY 1 ORDER BY 2 DESC
    """,
    # 5) Fleet composition by flag state (MID-derived ISO country).
    "fleet_by_flag.csv": """
        SELECT COALESCE(flag_country, '??') AS flag, COUNT(*) AS vessels
        FROM vessels
        WHERE is_target_type = TRUE
        GROUP BY 1 ORDER BY 2 DESC
    """,
    # 6) Spatial density on a 0.1-degree grid (heatmap-ready).
    "position_density_grid.csv": f"""
        SELECT ROUND(p.lon::numeric, 1) AS lon_bin,
               ROUND(p.lat::numeric, 1) AS lat_bin,
               COUNT(*) AS positions,
               COUNT(DISTINCT p.mmsi) AS vessels
        FROM positions p
        JOIN vessels v ON v.mmsi = p.mmsi
        WHERE {TARGET}
        GROUP BY 1, 2 ORDER BY positions DESC
    """,
    # 7) Temporal traffic volume per hour.
    "hourly_traffic.csv": f"""
        SELECT date_trunc('hour', p.recorded_at) AS hour,
               COUNT(*) AS positions,
               COUNT(DISTINCT p.mmsi) AS vessels
        FROM positions p
        JOIN vessels v ON v.mmsi = p.mmsi
        WHERE {TARGET}
        GROUP BY 1 ORDER BY 1
    """,
    # 8) Navigation-status breakdown (what vessels are doing).
    "nav_status_distribution.csv": f"""
        SELECT p.nav_status,
               CASE p.nav_status
                   WHEN 0 THEN 'Under way using engine'
                   WHEN 1 THEN 'At anchor'
                   WHEN 2 THEN 'Not under command'
                   WHEN 3 THEN 'Restricted manoeuvrability'
                   WHEN 4 THEN 'Constrained by draught'
                   WHEN 5 THEN 'Moored'
                   WHEN 6 THEN 'Aground'
                   WHEN 7 THEN 'Engaged in fishing'
                   WHEN 8 THEN 'Under way sailing'
                   WHEN 15 THEN 'Undefined'
                   ELSE 'Other/Reserved'
               END AS status_label,
               COUNT(*) AS positions,
               COUNT(DISTINCT p.mmsi) AS vessels
        FROM positions p
        JOIN vessels v ON v.mmsi = p.mmsi
        WHERE {TARGET}
        GROUP BY 1, 2 ORDER BY positions DESC
    """,
    # 9) Per-vessel activity summary.
    "vessel_activity.csv": f"""
        SELECT v.mmsi, v.name, v.ship_type_text AS type, v.flag_country,
               COUNT(*) AS positions,
               MIN(p.recorded_at) AS first_at,
               MAX(p.recorded_at) AS last_at,
               ROUND(AVG(p.sog) FILTER (WHERE {VALID_POSITION_SOG})::numeric, 2) AS avg_sog,
               ROUND(MAX(p.sog) FILTER (WHERE {VALID_POSITION_SOG})::numeric, 2) AS max_sog
        FROM positions p
        JOIN vessels v ON v.mmsi = p.mmsi
        WHERE {TARGET}
        GROUP BY 1, 2, 3, 4 ORDER BY positions DESC
    """,
}


def main() -> int:
    """Export every dataset to exports/*.csv and print a short summary."""

    settings = load_settings()
    out_dir = ROOT / "exports"
    out_dir.mkdir(exist_ok=True)

    with psycopg2.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            for filename, query in DATASETS.items():
                path = out_dir / filename
                copy_sql = f"COPY ({query}) TO STDOUT WITH CSV HEADER"
                with path.open("w", encoding="utf-8", newline="") as handle:
                    cur.copy_expert(copy_sql, handle)
                # row count = lines minus header
                rows = sum(1 for _ in path.open(encoding="utf-8")) - 1
                print(f"  {filename:32} {rows:>8} rows")

            # summary for immediate interpretation
            cur.execute(
                f"""
                SELECT COUNT(DISTINCT v.mmsi),
                       COUNT(*),
                       MIN(p.recorded_at), MAX(p.recorded_at),
                       EXTRACT(EPOCH FROM (MAX(p.recorded_at) - MIN(p.recorded_at))) / 3600
                FROM positions p JOIN vessels v ON v.mmsi = p.mmsi
                WHERE {TARGET}
                """
            )
            vessels, positions, first_at, last_at, span_h = cur.fetchone()

    print(f"\nOutput directory: {out_dir}")
    print(
        f"Target fleet: {vessels} vessels, {positions} positions, "
        f"span {first_at} -> {last_at} (~{span_h:.1f} h)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
