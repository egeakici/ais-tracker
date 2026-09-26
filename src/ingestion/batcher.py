"""Batch writers for high-throughput ingestion."""

from __future__ import annotations

import time
from io import StringIO
from typing import Any

import structlog
from psycopg2.extensions import connection as PsycopgConnection

from src.db.queries import upsert_vessel_static


logger = structlog.get_logger(__name__)


def _copy_value(value: Any) -> str:
    if value is None:
        return r"\N"
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


class PositionBatcher:
    """COPY-based batcher for position records."""

    columns = (
        "mmsi",
        "voyage_id",
        "recorded_at",
        "lat",
        "lon",
        "sog",
        "cog",
        "heading",
        "rot",
        "nav_status",
    )

    def __init__(self, batch_size: int = 1000, flush_interval_seconds: int = 5) -> None:
        self.batch_size = batch_size
        self.flush_interval_seconds = flush_interval_seconds
        self.rows: list[dict[str, Any]] = []
        self.last_flush = time.monotonic()
        self.seen: dict[tuple[int, str], float] = {}

    def add(self, row: dict[str, Any]) -> bool:
        """Add a position row, returning True when it should be flushed."""

        key = (int(row["mmsi"]), row["recorded_at"].isoformat())
        now = time.monotonic()
        self._evict_seen(now)
        if key in self.seen:
            return self.should_flush()
        self.seen[key] = now
        self.rows.append(row)
        return self.should_flush()

    def should_flush(self) -> bool:
        """Return whether current buffered rows should be flushed."""

        return bool(
            self.rows
            and (
                len(self.rows) >= self.batch_size
                or time.monotonic() - self.last_flush >= self.flush_interval_seconds
            )
        )

    def flush(self, conn: PsycopgConnection) -> int:
        """Flush buffered rows with COPY and return inserted row count."""

        if not self.rows:
            self.last_flush = time.monotonic()
            return 0
        buffer = StringIO()
        for row in self.rows:
            buffer.write("\t".join(_copy_value(row.get(column)) for column in self.columns))
            buffer.write("\n")
        buffer.seek(0)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TEMP TABLE positions_staging (
                        mmsi BIGINT NOT NULL,
                        voyage_id BIGINT NOT NULL,
                        recorded_at TIMESTAMPTZ NOT NULL,
                        lat DOUBLE PRECISION NOT NULL,
                        lon DOUBLE PRECISION NOT NULL,
                        sog DOUBLE PRECISION,
                        cog DOUBLE PRECISION,
                        heading SMALLINT,
                        rot DOUBLE PRECISION,
                        nav_status SMALLINT
                    ) ON COMMIT DROP
                    """
                )
                cur.copy_from(buffer, "positions_staging", columns=self.columns)
                cur.execute(
                    """
                    WITH inserted AS (
                        INSERT INTO positions (
                            mmsi, voyage_id, recorded_at, lat, lon, position_geog,
                            sog, cog, heading, rot, nav_status
                        )
                        SELECT
                            mmsi,
                            voyage_id,
                            recorded_at,
                            lat,
                            lon,
                            ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography,
                            sog,
                            cog,
                            heading,
                            rot,
                            nav_status
                        FROM positions_staging
                        ON CONFLICT (mmsi, recorded_at) DO NOTHING
                        RETURNING voyage_id
                    ),
                    counts AS (
                        SELECT voyage_id, COUNT(*) AS cnt
                        FROM inserted
                        GROUP BY voyage_id
                    )
                    UPDATE voyages v
                    SET position_count = v.position_count + counts.cnt,
                        updated_at = NOW()
                    FROM counts
                    WHERE v.voyage_id = counts.voyage_id
                    RETURNING counts.cnt
                    """
                )
                inserted = sum(count for (count,) in cur.fetchall())
        except Exception:
            logger.exception("position_batch_flush_failed", batch_size=len(self.rows))
            raise
        finally:
            self.rows.clear()
            self.last_flush = time.monotonic()
        return int(inserted)

    def _evict_seen(self, now: float) -> None:
        cutoff = now - 600
        if len(self.seen) < self.batch_size * 20:
            return
        self.seen = {key: ts for key, ts in self.seen.items() if ts >= cutoff}


class VesselStaticBatcher:
    """Batcher for lower-volume ShipStaticData upserts."""

    def __init__(self, batch_size: int = 100) -> None:
        self.batch_size = batch_size
        self.rows: list[dict[str, Any]] = []

    def add(self, row: dict[str, Any]) -> bool:
        """Add a static vessel row, returning True when it should be flushed."""

        self.rows.append(row)
        return len(self.rows) >= self.batch_size

    def flush(self, conn: PsycopgConnection) -> int:
        """Upsert buffered static vessel rows."""

        if not self.rows:
            return 0
        rows = list(self.rows)
        upsert_vessel_static(conn, rows)
        del self.rows[: len(rows)]
        return len(rows)
