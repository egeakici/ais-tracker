"""Print core AIS data verification checks."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings
from src.db.connection import close_pool, get_connection, init_pool
from src.db.queries import fetch_verification_stats


def _json_default(value: object) -> str:
    if isinstance(value, (datetime, date, Decimal)):
        return str(value)
    return repr(value)


def main() -> int:
    """Fetch and print verification stats as JSON."""

    settings = load_settings()
    init_pool(settings.database_url, minconn=1, maxconn=2)
    try:
        with get_connection() as conn:
            stats = fetch_verification_stats(conn)
        print(json.dumps(stats, indent=2, default=_json_default))
    finally:
        close_pool()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
