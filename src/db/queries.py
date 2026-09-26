"""Database query helpers for ingestion and maintenance scripts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg2.extensions import connection as PsycopgConnection
from psycopg2.extras import RealDictCursor, execute_values

from config.ship_type_codes import ship_type_text


def _merge_vessel_static_rows(vessels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge duplicate static rows by MMSI before one ON CONFLICT statement."""

    merged: dict[int, dict[str, Any]] = {}
    for vessel in vessels:
        mmsi = int(vessel["mmsi"])
        if mmsi not in merged:
            merged[mmsi] = dict(vessel)
            merged[mmsi]["mmsi"] = mmsi
            continue
        current = merged[mmsi]
        for key, value in vessel.items():
            if value is not None:
                current[key] = value
    return list(merged.values())


def load_active_voyages(conn: PsycopgConnection) -> dict[int, int]:
    """Load active voyage IDs keyed by MMSI."""

    with conn.cursor() as cur:
        cur.execute("SELECT mmsi, voyage_id FROM voyages WHERE is_active = TRUE")
        return {int(mmsi): int(voyage_id) for mmsi, voyage_id in cur.fetchall()}


def load_target_vessel_mmsis(conn: PsycopgConnection) -> set[int]:
    """Load MMSIs for vessels confirmed as cargo/tanker targets."""

    with conn.cursor() as cur:
        cur.execute("SELECT mmsi FROM vessels WHERE ship_type BETWEEN 70 AND 89")
        return {int(row[0]) for row in cur.fetchall()}


def ensure_minimal_vessel(conn: PsycopgConnection, mmsi: int, name: str | None = None) -> None:
    """Create or touch a minimal vessel record for position-only messages."""

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO vessels (mmsi, name)
            VALUES (%s, %s)
            ON CONFLICT (mmsi) DO UPDATE SET
                name = COALESCE(vessels.name, EXCLUDED.name),
                last_seen_at = NOW()
            """,
            (mmsi, name),
        )


def create_voyage(
    conn: PsycopgConnection,
    *,
    mmsi: int,
    recorded_at: datetime,
    lat: float,
    lon: float,
) -> int:
    """Create a new active voyage and return its ID."""

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO voyages (mmsi, entered_at, entry_lat, entry_lon)
            VALUES (%s, %s, %s, %s)
            RETURNING voyage_id
            """,
            (mmsi, recorded_at, lat, lon),
        )
        return int(cur.fetchone()[0])


def upsert_vessel_static(conn: PsycopgConnection, vessels: list[dict[str, Any]]) -> None:
    """Upsert static vessel records and update active voyage metadata."""

    if not vessels:
        return
    vessels = _merge_vessel_static_rows(vessels)

    values = [
        (
            vessel["mmsi"],
            vessel.get("imo"),
            vessel.get("name"),
            vessel.get("callsign"),
            vessel.get("ship_type"),
            ship_type_text(vessel.get("ship_type")),
            vessel.get("is_target_type"),
            vessel.get("length_m"),
            vessel.get("width_m"),
            vessel.get("flag_country"),
            vessel.get("destination"),
            vessel.get("eta"),
            vessel.get("draft"),
        )
        for vessel in vessels
    ]
    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO vessels (
                mmsi, imo, name, callsign, ship_type, ship_type_text, is_target_type,
                length_m, width_m, flag_country
            )
            VALUES %s
            ON CONFLICT (mmsi) DO UPDATE SET
                imo = COALESCE(EXCLUDED.imo, vessels.imo),
                name = COALESCE(EXCLUDED.name, vessels.name),
                callsign = COALESCE(EXCLUDED.callsign, vessels.callsign),
                ship_type = COALESCE(EXCLUDED.ship_type, vessels.ship_type),
                ship_type_text = COALESCE(EXCLUDED.ship_type_text, vessels.ship_type_text),
                is_target_type = COALESCE(EXCLUDED.is_target_type, vessels.is_target_type),
                length_m = COALESCE(EXCLUDED.length_m, vessels.length_m),
                width_m = COALESCE(EXCLUDED.width_m, vessels.width_m),
                flag_country = COALESCE(EXCLUDED.flag_country, vessels.flag_country),
                last_seen_at = NOW(),
                last_updated_at = NOW()
            """,
            [
                (
                    mmsi,
                    imo,
                    name,
                    callsign,
                    ship_type,
                    text,
                    is_target,
                    length_m,
                    width_m,
                    flag_country,
                )
                for (
                    mmsi,
                    imo,
                    name,
                    callsign,
                    ship_type,
                    text,
                    is_target,
                    length_m,
                    width_m,
                    flag_country,
                    _destination,
                    _eta,
                    _draft,
                ) in values
            ],
        )
        execute_values(
            cur,
            """
            UPDATE voyages AS v
            SET declared_destination = COALESCE(data.destination, v.declared_destination),
                reported_draft_m = COALESCE(data.draft, v.reported_draft_m),
                updated_at = NOW()
            FROM (VALUES %s) AS data(mmsi, destination, eta, draft)
            WHERE v.mmsi = data.mmsi AND v.is_active = TRUE
            """,
            [(mmsi, destination, eta, draft) for mmsi, *_rest, destination, eta, draft in values],
        )


def fetch_verification_stats(conn: PsycopgConnection) -> dict[str, Any]:
    """Return core verification metrics used by scripts/verify_data.py."""

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT COUNT(*) AS count FROM vessels")
        raw_vessels = cur.fetchone()["count"]
        cur.execute("SELECT COUNT(*) AS count FROM positions")
        raw_positions = cur.fetchone()["count"]
        cur.execute(
            """
            SELECT COUNT(*) AS count
            FROM vessels
            WHERE ship_type BETWEEN 70 AND 89
            """
        )
        target_vessels = cur.fetchone()["count"]
        cur.execute(
            """
            SELECT COUNT(*) AS count
            FROM positions p
            JOIN vessels v ON v.mmsi = p.mmsi
            WHERE v.ship_type BETWEEN 70 AND 89
            """
        )
        target_positions = cur.fetchone()["count"]
        cur.execute(
            """
            SELECT COUNT(*) AS count
            FROM voyages vo
            JOIN vessels v ON v.mmsi = vo.mmsi
            WHERE vo.is_active = TRUE
              AND v.ship_type BETWEEN 70 AND 89
            """
        )
        target_active_voyages = cur.fetchone()["count"]
        cur.execute(
            """
            SELECT COUNT(*) AS count
            FROM positions p
            LEFT JOIN vessels v ON v.mmsi = p.mmsi
            WHERE v.ship_type IS NULL
            """
        )
        unknown_type_positions = cur.fetchone()["count"]
        cur.execute(
            """
            SELECT COUNT(*) AS count
            FROM positions p
            JOIN vessels v ON v.mmsi = p.mmsi
            JOIN regions r ON r.name = 'TR_MARITIME_ZONE'
            WHERE NOT ST_Contains(r.boundary::geometry, p.position_geog::geometry)
              AND v.ship_type BETWEEN 70 AND 89
            """
        )
        outside_polygon = cur.fetchone()["count"]
        cur.execute(
            """
            SELECT v.mmsi, v.name, v.ship_type_text, COUNT(p.position_id) AS msg_count
            FROM positions p
            JOIN vessels v ON v.mmsi = p.mmsi
            WHERE v.ship_type BETWEEN 70 AND 89
            GROUP BY v.mmsi, v.name, v.ship_type_text
            ORDER BY msg_count DESC
            LIMIT 20
            """
        )
        top_vessels = list(cur.fetchall())
        cur.execute(
            """
            SELECT v.ship_type_text, COUNT(DISTINCT v.mmsi) AS vessel_count
            FROM vessels v
            WHERE v.is_target_type = TRUE
            GROUP BY v.ship_type_text
            ORDER BY vessel_count DESC
            """
        )
        ship_type_distribution = list(cur.fetchall())
    return {
        "vessels": target_vessels,
        "positions": target_positions,
        "active_voyages": target_active_voyages,
        "raw_vessels": raw_vessels,
        "raw_positions": raw_positions,
        "unknown_type_positions": unknown_type_positions,
        "outside_polygon": outside_polygon,
        "top_vessels": top_vessels,
        "ship_type_distribution": ship_type_distribution,
    }
