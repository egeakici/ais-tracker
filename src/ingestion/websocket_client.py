"""AISStream.io websocket client."""

from __future__ import annotations

import asyncio
import inspect
import json
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
import websockets
from websockets.exceptions import ConnectionClosed

from config.polygon_coords import BOUNDING_BOX


logger = structlog.get_logger(__name__)
AISSTREAM_URL = "wss://stream.aisstream.io/v0/stream"
MessageHandler = Callable[[dict[str, Any]], Awaitable[None] | None]


def build_subscription(api_key: str) -> dict[str, Any]:
    """Build the AISStream subscription payload."""

    return {
        "APIKey": api_key,
        "BoundingBoxes": BOUNDING_BOX,
        "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
    }


async def _call_handler(handler: MessageHandler, message: dict[str, Any]) -> None:
    result = handler(message)
    if inspect.isawaitable(result):
        await result


async def connect_with_retry(
    api_key: str,
    process: MessageHandler,
    stop_event: asyncio.Event,
    url: str = AISSTREAM_URL,
    open_timeout_seconds: int = 60,
) -> None:
    """Connect to AISStream and call `process` for each decoded JSON message."""

    backoff = 1
    while not stop_event.is_set():
        try:
            logger.info(
                "aisstream_connecting",
                url=url,
                open_timeout_seconds=open_timeout_seconds,
            )
            async with websockets.connect(
                url,
                open_timeout=open_timeout_seconds,
                ping_interval=20,
                ping_timeout=20,
            ) as websocket:
                await websocket.send(json.dumps(build_subscription(api_key)))
                logger.info("aisstream_connected")
                backoff = 1
                async for raw in websocket:
                    if stop_event.is_set():
                        break
                    try:
                        message = json.loads(raw)
                    except json.JSONDecodeError:
                        logger.warning("invalid_json_message")
                        continue
                    await _call_handler(process, message)
        except (ConnectionClosed, OSError, asyncio.TimeoutError) as exc:
            if stop_event.is_set():
                break
            logger.warning(
                "aisstream_connection_lost",
                error_type=type(exc).__name__,
                error=str(exc),
                retry_seconds=backoff,
            )
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)
