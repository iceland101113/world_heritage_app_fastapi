import asyncio

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import async_database_url


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgres://u:p@db:5432/app", "postgresql+asyncpg://u:p@db:5432/app"),
        ("postgresql://u:p@db/app", "postgresql+asyncpg://u:p@db/app"),
        ("postgresql+asyncpg://u:p@db/app", "postgresql+asyncpg://u:p@db/app"),
        # Fly Postgres attaches DATABASE_URL with libpq's sslmode.
        (
            "postgres://u:p@db.flycast:5432/app?sslmode=disable",
            "postgresql+asyncpg://u:p@db.flycast:5432/app?ssl=disable",
        ),
        ("postgres://u:p%40x@db/app?sslmode=require", "postgresql+asyncpg://u:p%40x@db/app?ssl=require"),
    ],
)
def test_async_database_url(url: str, expected: str) -> None:
    assert async_database_url(url) == expected


def test_converted_sslmode_url_is_accepted_by_asyncpg() -> None:
    # Port 1 refuses the connection; the point is that asyncpg gets past
    # argument parsing instead of raising TypeError for `sslmode`.
    engine = create_async_engine(async_database_url("postgres://u:p@127.0.0.1:1/app?sslmode=disable"))

    async def connect() -> None:
        try:
            async with engine.connect():
                pass
        finally:
            await engine.dispose()

    with pytest.raises(OSError):
        asyncio.run(connect())
