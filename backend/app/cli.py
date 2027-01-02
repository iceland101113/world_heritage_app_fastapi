"""Command line tasks.

uv run python -m app.cli update-heritages            # dry run: show what would change
uv run python -m app.cli update-heritages --apply    # write it
uv run python -m app.cli restore-heritages BACKUP    # undo an update
uv run python -m app.cli import-heritages [CSV_PATH] # new database only: deletes every record first
"""

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import async_database_url, get_settings
from app.importer import DEFAULT_CSV, import_csv
from app.updater import UpdateError, load_data, report, restore_backup, update_heritages


@asynccontextmanager
async def _session() -> AsyncIterator[AsyncSession]:
    # Own engine: the CLI runs in its own event loop, separate from the web app.
    engine = create_async_engine(async_database_url(get_settings().database_url))
    try:
        async with async_sessionmaker(engine)() as session:
            yield session
    finally:
        await engine.dispose()


async def _import(path: Path) -> None:
    async with _session() as session:
        imported, failed = await import_csv(session, path)
    print(f"Imported {imported} heritages ({failed} failed)")


async def _update(apply: bool, expect: str | None) -> None:
    async with _session() as session:
        plan, backup = await update_heritages(session, load_data(), apply=apply, expect=expect)
    print(report(plan))
    print()
    if not apply:
        print(f"Dry run: nothing was written. To write this: update-heritages --apply --expect {plan.digest}")
    elif backup is None:
        print("Already up to date: nothing was written.")
    else:
        print(f"Updated. To undo: restore-heritages {backup}")


async def _restore(backup: str) -> None:
    async with _session() as session:
        count = await restore_backup(session, backup)
    print(f"Restored {count} heritages from {backup}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import-heritages", help="replace all heritages with the rows of a CSV file")
    imp.add_argument("path", nargs="?", default=DEFAULT_CSV, help=f"CSV file (default: ./{DEFAULT_CSV})")
    upd = sub.add_parser("update-heritages", help="update from data/unesco, keeping ids (dry run unless --apply)")
    upd.add_argument("--apply", action="store_true", help="write the changes, after copying the table to a backup")
    upd.add_argument("--expect", metavar="PLAN", help="only write if the plan is the one a dry run printed")
    res = sub.add_parser("restore-heritages", help="replace all heritages with a backup made by update-heritages")
    res.add_argument("backup", help="backup table name")
    args = parser.parse_args(argv)

    if args.command == "import-heritages":
        asyncio.run(_import(Path(args.path).expanduser().resolve()))
        return
    try:
        if args.command == "update-heritages":
            asyncio.run(_update(args.apply, args.expect))
        else:
            asyncio.run(_restore(args.backup))
    except UpdateError as e:
        sys.exit(f"Error: {e}")


if __name__ == "__main__":
    main()
