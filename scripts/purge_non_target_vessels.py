"""Remove vessels with known non-target ship types from the database."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2.extras import RealDictCursor

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings


def fetch_non_target_summary(conn: psycopg2.extensions.connection) -> dict[str, Any]:
    """Return counts for known non-target vessels and their dependent records."""

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT
                ship_type,
                ship_type_text,
                COUNT(*) AS vessel_count
            FROM vessels
            WHERE ship_type IS NOT NULL
              AND NOT (ship_type BETWEEN 70 AND 89)
            GROUP BY ship_type, ship_type_text
            ORDER BY ship_type
            """
        )
        by_ship_type = list(cur.fetchall())
        cur.execute(
            """
            WITH mmsi_to_remove AS (
                SELECT mmsi
                FROM vessels
                WHERE ship_type IS NOT NULL
                  AND NOT (ship_type BETWEEN 70 AND 89)
            ),
            voyage_ids AS (
                SELECT voyage_id FROM voyages WHERE mmsi IN (SELECT mmsi FROM mmsi_to_remove)
            )
            SELECT
                (SELECT COUNT(*) FROM mmsi_to_remove) AS vessels,
                (SELECT COUNT(*) FROM positions WHERE mmsi IN (SELECT mmsi FROM mmsi_to_remove))
                    AS positions,
                (SELECT COUNT(*) FROM voyages WHERE mmsi IN (SELECT mmsi FROM mmsi_to_remove))
                    AS voyages,
                (SELECT COUNT(*) FROM port_calls WHERE voyage_id IN (SELECT voyage_id FROM voyage_ids))
                    AS port_calls,
                (SELECT COUNT(*) FROM voyage_tracks WHERE voyage_id IN (SELECT voyage_id FROM voyage_ids))
                    AS voyage_tracks
            """
        )
        totals = dict(cur.fetchone())
    return {"totals": totals, "by_ship_type": by_ship_type}


def purge_non_target_vessels(conn: psycopg2.extensions.connection) -> dict[str, int]:
    """Delete known non-target vessels and dependent records in one transaction."""

    deleted: dict[str, int] = {}
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TEMP TABLE mmsi_to_remove ON COMMIT DROP AS
            SELECT mmsi
            FROM vessels
            WHERE ship_type IS NOT NULL
              AND NOT (ship_type BETWEEN 70 AND 89)
            """
        )
        cur.execute(
            """
            CREATE TEMP TABLE voyage_ids_to_remove ON COMMIT DROP AS
            SELECT voyage_id
            FROM voyages
            WHERE mmsi IN (SELECT mmsi FROM mmsi_to_remove)
            """
        )

        cur.execute(
            "DELETE FROM voyage_tracks WHERE voyage_id IN (SELECT voyage_id FROM voyage_ids_to_remove)"
        )
        deleted["voyage_tracks"] = cur.rowcount

        cur.execute(
            "DELETE FROM port_calls WHERE voyage_id IN (SELECT voyage_id FROM voyage_ids_to_remove)"
        )
        deleted["port_calls"] = cur.rowcount

        cur.execute("DELETE FROM positions WHERE mmsi IN (SELECT mmsi FROM mmsi_to_remove)")
        deleted["positions"] = cur.rowcount

        cur.execute("DELETE FROM voyages WHERE mmsi IN (SELECT mmsi FROM mmsi_to_remove)")
        deleted["voyages"] = cur.rowcount

        cur.execute("DELETE FROM vessels WHERE mmsi IN (SELECT mmsi FROM mmsi_to_remove)")
        deleted["vessels"] = cur.rowcount
    return deleted


def main() -> int:
    """CLI entry point."""

    parser = argparse.ArgumentParser(
        description="Purge known non-target vessels; keeps only ship_type 70-89 and unknowns."
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually delete rows. Without this flag only prints counts.",
    )
    args = parser.parse_args()

    settings = load_settings()
    with psycopg2.connect(settings.database_url) as conn:
        summary = fetch_non_target_summary(conn)
        print("Known non-target rows:")
        print(json.dumps(summary, indent=2, default=str))

        if not args.execute:
            print("\nDry run only. Re-run with --execute after stopping main.py to delete these rows.")
            return 0

        deleted = purge_non_target_vessels(conn)
        conn.commit()
        print("\nDeleted rows:")
        print(json.dumps(deleted, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
