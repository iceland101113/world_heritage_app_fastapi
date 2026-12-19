"""Command line tasks.

uv run python -m app.cli import-heritages [CSV_PATH]
"""

import argparse
import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import async_database_url, get_settings
from app.importer import DEFAULT_CSV, import_csv


async def _import(path: Path) -> None:
    # Own engine: the CLI runs in its own event loop, separate from the web app.
    engine = create_async_engine(async_database_url(get_settings().database_url))
    try:
        async with async_sessionmaker(engine)() as session:
            imported, failed = await import_csv(session, path)
        print(f"Imported {imported} heritages ({failed} failed)")
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import-heritages", help="replace all heritages with the rows of a CSV file")
    imp.add_argument("path", nargs="?", default=DEFAULT_CSV, help=f"CSV file (default: ./{DEFAULT_CSV})")
    args = parser.parse_args(argv)

    if args.command == "import-heritages":
        asyncio.run(_import(Path(args.path).expanduser().resolve()))


if __name__ == "__main__":
    main()
