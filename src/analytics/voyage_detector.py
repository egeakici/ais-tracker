"""Inline voyage assignment for incoming positions."""

from __future__ import annotations

from psycopg2.extensions import connection as PsycopgConnection

from src.db import queries


class VoyageDetector:
    """Assign positions to active voyages using an in-memory MMSI cache."""

    def __init__(self, active_voyages: dict[int, int] | None = None) -> None:
        self.active_voyages = active_voyages or {}

    @classmethod
    def from_database(cls, conn: PsycopgConnection) -> "VoyageDetector":
        """Build a detector from active voyages in the database."""

        return cls(queries.load_active_voyages(conn))

    def assign_voyage(self, conn: PsycopgConnection, position: dict) -> int:
        """Return the active voyage ID for a position, creating one if needed."""

        mmsi = int(position["mmsi"])
        voyage_id = self.active_voyages.get(mmsi)
        if voyage_id is not None:
            return voyage_id
        queries.ensure_minimal_vessel(conn, mmsi, position.get("ship_name"))
        voyage_id = queries.create_voyage(
            conn,
            mmsi=mmsi,
            recorded_at=position["recorded_at"],
            lat=position["lat"],
            lon=position["lon"],
        )
        self.active_voyages[mmsi] = voyage_id
        return voyage_id

    def forget(self, mmsi: int) -> None:
        """Remove a closed voyage from the cache."""

        self.active_voyages.pop(mmsi, None)
