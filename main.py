"""AIS Tracker ingestion entry point."""

from __future__ import annotations

import asyncio
import signal
import time
from collections import Counter
from typing import Any

import structlog

from config.settings import load_settings
from src.analytics.voyage_detector import VoyageDetector
from src.db.connection import close_pool, get_connection, init_pool
from src.db.queries import load_target_vessel_mmsis
from src.ingestion.batcher import PositionBatcher, VesselStaticBatcher
from src.ingestion.parser import parse_position_report, parse_ship_static_data
from src.ingestion.polygon_filter import PolygonFilter
from src.ingestion.websocket_client import connect_with_retry
from src.utils.logging import configure_logging


logger = structlog.get_logger(__name__)


def _install_signal_handlers(stop_event: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            signal.signal(sig, lambda _sig, _frame: stop_event.set())


async def main() -> int:
    """Run the AISStream ingestion service."""

    settings = load_settings()
    configure_logging(settings.log_level)
    if not settings.aisstream_api_key:
        logger.error("missing_aisstream_api_key")
        return 1

    init_pool(settings.database_url)
    stop_event = asyncio.Event()
    _install_signal_handlers(stop_event)
    polygon = PolygonFilter()
    position_batcher = PositionBatcher(
        batch_size=settings.batch_size,
        flush_interval_seconds=settings.batch_flush_interval_seconds,
    )
    static_batcher = VesselStaticBatcher(batch_size=1)
    with get_connection() as conn:
        detector = VoyageDetector.from_database(conn)
        target_mmsis = load_target_vessel_mmsis(conn)
    counters: Counter[str] = Counter()
    last_stats_log = time.monotonic()

    def log_ingestion_stats(force: bool = False) -> None:
        nonlocal last_stats_log
        now = time.monotonic()
        if not force and now - last_stats_log < 30:
            return
        last_stats_log = now
        logger.info(
            "ingestion_stats",
            total_messages=counters["total_messages"],
            position_messages=counters["position_messages"],
            position_parse_failed=counters["position_parse_failed"],
            position_inside_polygon=counters["position_inside_polygon"],
            position_outside_polygon=counters["position_outside_polygon"],
            position_skipped_not_target=counters["position_skipped_not_target"],
            static_messages=counters["static_messages"],
            static_parse_failed=counters["static_parse_failed"],
            static_target=counters["static_target"],
            static_skipped_not_target=counters["static_skipped_not_target"],
            buffered_positions=len(position_batcher.rows),
            buffered_static=len(static_batcher.rows),
            active_voyage_cache=len(detector.active_voyages),
            target_vessel_cache=len(target_mmsis),
        )

    def handle_position(position: dict[str, Any]) -> None:
        mmsi = int(position["mmsi"])
        voyage_id = detector.active_voyages.get(mmsi)
        if voyage_id is None:
            with get_connection() as conn:
                voyage_id = detector.assign_voyage(conn, position)
        position["voyage_id"] = voyage_id
        if position_batcher.add(position):
            with get_connection() as conn:
                inserted = position_batcher.flush(conn)
            logger.info("positions_flushed", inserted=inserted)

    def handle_static(static_data: dict[str, Any]) -> None:
        if static_batcher.add(static_data):
            with get_connection() as conn:
                updated = static_batcher.flush(conn)
            logger.info("static_vessels_flushed", updated=updated)

    async def process(message: dict[str, Any]) -> None:
        counters["total_messages"] += 1
        message_type = message.get("MessageType")
        if message_type == "PositionReport":
            counters["position_messages"] += 1
            position = parse_position_report(message)
            if position is None:
                counters["position_parse_failed"] += 1
                log_ingestion_stats()
                return
            if not polygon.contains(position["lon"], position["lat"]):
                counters["position_outside_polygon"] += 1
                log_ingestion_stats()
                return
            if int(position["mmsi"]) not in target_mmsis:
                counters["position_skipped_not_target"] += 1
                log_ingestion_stats()
                return
            counters["position_inside_polygon"] += 1
            await asyncio.to_thread(handle_position, position)
            log_ingestion_stats()
            return
        if message_type == "ShipStaticData":
            counters["static_messages"] += 1
            static_data = parse_ship_static_data(message)
            if static_data is None:
                counters["static_parse_failed"] += 1
                log_ingestion_stats()
                return
            if static_data.get("is_target_type") is not True:
                counters["static_skipped_not_target"] += 1
                target_mmsis.discard(int(static_data["mmsi"]))
                log_ingestion_stats()
                return
            counters["static_target"] += 1
            target_mmsis.add(int(static_data["mmsi"]))
            await asyncio.to_thread(handle_static, static_data)
            log_ingestion_stats()

    try:
        await connect_with_retry(
            settings.aisstream_api_key,
            process,
            stop_event,
            open_timeout_seconds=settings.aisstream_open_timeout_seconds,
        )
    finally:
        with get_connection() as conn:
            inserted = position_batcher.flush(conn)
            updated = static_batcher.flush(conn)
        log_ingestion_stats(force=True)
        logger.info("shutdown_flush_complete", inserted_positions=inserted, updated_vessels=updated)
        close_pool()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
