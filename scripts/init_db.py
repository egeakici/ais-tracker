"""Run SQL migrations in numeric order."""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg2
import structlog

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings
from src.utils.logging import configure_logging


logger = structlog.get_logger(__name__)


def main() -> int:
    """Execute all `sql/*.sql` files in sorted order."""

    settings = load_settings()
    configure_logging(settings.log_level)
    sql_files = sorted((ROOT / "sql").glob("*.sql"))
    if not sql_files:
        logger.error("no_sql_files_found")
        return 1

    with psycopg2.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            for sql_file in sql_files:
                logger.info("running_migration", file=str(sql_file.relative_to(ROOT)))
                try:
                    cur.execute(sql_file.read_text(encoding="utf-8-sig"))
                    conn.commit()
                except Exception:
                    conn.rollback()
                    logger.exception("migration_failed", file=str(sql_file.relative_to(ROOT)))
                    return 1
    logger.info("migrations_complete", count=len(sql_files))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
