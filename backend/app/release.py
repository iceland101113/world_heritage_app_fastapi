"""Fly `release_command`: bring the schema to Alembic head without touching data.

The production `world_heritages` table was created by Rails, so Alembic's
baseline (0001, which only runs CREATE TABLE) must be recorded instead of run.
If the table exists and Alembic has never run here (`alembic_version` missing),
stamp the baseline first; then `alembic upgrade head` as usual. A database that
was already stamped by hand (`alembic stamp head`) just gets the upgrade.

    python -m app.release
"""

import asyncio
from pathlib import Path

from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command
from app.config import async_database_url, get_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
BASELINE_REVISION = "0001"


async def _table_names(url: str) -> set[str]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            return await conn.run_sync(lambda sync_conn: set(inspect(sync_conn).get_table_names()))
    finally:
        await engine.dispose()


def needs_baseline_stamp(tables: set[str]) -> bool:
    return "world_heritages" in tables and "alembic_version" not in tables


def main() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    tables = asyncio.run(_table_names(async_database_url(get_settings().database_url)))
    if needs_baseline_stamp(tables):
        print(f"world_heritages exists without alembic_version: stamping baseline {BASELINE_REVISION}", flush=True)
        command.stamp(config, BASELINE_REVISION)
    command.upgrade(config, "head")


if __name__ == "__main__":
    main()
