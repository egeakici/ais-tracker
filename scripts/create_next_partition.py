"""Create the next monthly positions partition."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg2
from psycopg2 import sql

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings


def _month_bounds(now: datetime) -> tuple[datetime, datetime]:
    year = now.year + (1 if now.month == 12 else 0)
    month = 1 if now.month == 12 else now.month + 1
    start = datetime(year, month, 1, tzinfo=UTC)
    end_year = year + (1 if month == 12 else 0)
    end_month = 1 if month == 12 else month + 1
    end = datetime(end_year, end_month, 1, tzinfo=UTC)
    return start, end


def main() -> int:
    """Create next month's positions partition if missing."""

    settings = load_settings()
    start, end = _month_bounds(datetime.now(UTC))
    table_name = f"positions_{start:%Y_%m}"
    statement = sql.SQL(
        """
        CREATE TABLE IF NOT EXISTS {table} PARTITION OF positions
        FOR VALUES FROM ({start}) TO ({end})
        """
    ).format(
        table=sql.Identifier(table_name),
        start=sql.Literal(start.isoformat()),
        end=sql.Literal(end.isoformat()),
    )
    with psycopg2.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(statement)
            conn.commit()
    print(f"Ensured partition {table_name} for {start.date()} to {end.date()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
