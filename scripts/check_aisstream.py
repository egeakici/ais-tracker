"""Check AISStream websocket connectivity without writing to the database."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings
from src.ingestion.websocket_client import AISSTREAM_URL, build_subscription


async def check() -> int:
    """Connect, subscribe, and wait briefly for the first websocket message."""

    settings = load_settings()
    if not settings.aisstream_api_key:
        print("AISSTREAM_API_KEY is missing in .env")
        return 1

    print(
        "Connecting to "
        f"{AISSTREAM_URL} with open timeout {settings.aisstream_open_timeout_seconds}s..."
    )
    try:
        async with websockets.connect(
            AISSTREAM_URL,
            open_timeout=settings.aisstream_open_timeout_seconds,
            ping_interval=20,
            ping_timeout=20,
        ) as websocket:
            await websocket.send(json.dumps(build_subscription(settings.aisstream_api_key)))
            print("Connected and subscription sent. Waiting up to 30s for first message...")
            raw = await asyncio.wait_for(websocket.recv(), timeout=30)
    except Exception as exc:
        print(f"Connection check failed: {type(exc).__name__}: {exc}")
        return 1

    print(f"Received first message ({len(raw)} bytes). AISStream connectivity is OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(check()))
