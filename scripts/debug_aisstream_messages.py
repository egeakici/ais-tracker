"""Sample AISStream messages and report parser/polygon counts without DB writes."""

from __future__ import annotations

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import websockets

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings
from src.ingestion.parser import parse_position_report, parse_ship_static_data
from src.ingestion.polygon_filter import PolygonFilter
from src.ingestion.websocket_client import AISSTREAM_URL, build_subscription


async def sample_messages(max_messages: int = 200, timeout_seconds: int = 60) -> int:
    """Read a bounded AISStream sample and print parsing/filtering counters."""

    settings = load_settings()
    polygon = PolygonFilter()
    message_types: Counter[str] = Counter()
    counters: Counter[str] = Counter()
    samples: dict[str, dict[str, Any]] = {}
    failed_position_sample: dict[str, Any] | None = None

    print(f"Connecting to {AISSTREAM_URL}...")
    async with websockets.connect(
        AISSTREAM_URL,
        open_timeout=settings.aisstream_open_timeout_seconds,
        ping_interval=20,
        ping_timeout=20,
    ) as websocket:
        await websocket.send(json.dumps(build_subscription(settings.aisstream_api_key)))
        print(f"Sampling up to {max_messages} messages for {timeout_seconds}s...")

        deadline = asyncio.get_running_loop().time() + timeout_seconds
        while counters["total"] < max_messages:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                break
            try:
                raw = await asyncio.wait_for(websocket.recv(), timeout=remaining)
            except TimeoutError:
                break
            counters["total"] += 1
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                counters["invalid_json"] += 1
                continue

            message_type = str(message.get("MessageType"))
            message_types[message_type] += 1
            samples.setdefault(message_type, message)

            if message_type == "PositionReport":
                position = parse_position_report(message)
                if position is None:
                    counters["position_parse_failed"] += 1
                    if failed_position_sample is None:
                        failed_position_sample = message
                    continue
                counters["position_parsed"] += 1
                if polygon.contains(position["lon"], position["lat"]):
                    counters["position_inside_polygon"] += 1
                else:
                    counters["position_outside_polygon"] += 1

            if message_type == "ShipStaticData":
                static = parse_ship_static_data(message)
                if static is None:
                    counters["static_parse_failed"] += 1
                    continue
                counters["static_parsed"] += 1
                if static.get("is_target_type") is True:
                    counters["static_target"] += 1
                elif static.get("is_target_type") is False:
                    counters["static_non_target"] += 1
                else:
                    counters["static_unknown_type"] += 1

    print("\nMessage types:")
    for key, value in message_types.most_common():
        print(f"  {key}: {value}")

    print("\nCounters:")
    for key, value in counters.most_common():
        print(f"  {key}: {value}")

    print("\nSample message keys:")
    for key, sample in samples.items():
        metadata = sample.get("MetaData") or {}
        print(f"  {key}: top={list(sample.keys())}, metadata={list(metadata.keys())}")

    if failed_position_sample is not None:
        metadata = failed_position_sample.get("MetaData") or {}
        report = (failed_position_sample.get("Message") or {}).get("PositionReport") or {}
        print("\nFirst failed PositionReport sample:")
        print(f"  metadata={metadata}")
        print(f"  report={report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(sample_messages()))
