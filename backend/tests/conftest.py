import os

# Must be set before the app (and its engine) is imported.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://localhost/world_heritage_fastapi_test")
os.environ.setdefault("SESSION_SECRET", "test-secret")

import asyncio  # noqa: E402
import itertools  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402
from datetime import UTC, datetime  # noqa: E402
from decimal import Decimal  # noqa: E402
from typing import Any  # noqa: E402

import asyncpg  # noqa: E402
import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import insert, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app import ratelimit  # noqa: E402
from app.config import async_database_url  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, WorldHeritage  # noqa: E402
from app.services.index_cache import index_cache  # noqa: E402


async def _ensure_database() -> None:
    url = make_url(async_database_url(os.environ["DATABASE_URL"]))
    conn = await asyncpg.connect(
        host=url.host, port=url.port, user=url.username, password=url.password, database="postgres"
    )
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{url.database}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session", autouse=True)
async def database() -> AsyncIterator[None]:
    await _ensure_database()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def clean_state() -> AsyncIterator[None]:
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE world_heritages RESTART IDENTITY"))
    index_cache.clear()
    ratelimit.reset()
    yield


_sequence = itertools.count(1)


def heritage_attrs(**overrides: Any) -> dict[str, Any]:
    """Same defaults as spec/factories/world_heritage.rb."""
    now = datetime.now(UTC).replace(tzinfo=None)
    attrs: dict[str, Any] = {
        "unique_number": next(_sequence),
        "name_en": "test heritage",
        "name_fr": "patrimoine test",
        "name_zh": "測試遺產",
        "short_description_en": "test short description",
        "short_description_fr": "courte description test",
        "short_description_zh": "測試簡介",
        "states_name_en": "Australia",
        "states_name_fr": "Australie",
        "states_name_zh": "澳洲",
        "region_en": "Asia and the Pacific",
        "region_fr": "Asie et Pacifique",
        "region_zh": "亞太地區",
        "category": "Natural",
        "date_inscribed": 1981,
        "longitude": Decimal(0),
        "latitude": Decimal(0),
        "created_at": now,
        "updated_at": now,
    }
    attrs.update(overrides)
    return attrs


async def create_heritage(**overrides: Any) -> WorldHeritage:
    async with SessionLocal() as session:
        stmt = insert(WorldHeritage).values(**heritage_attrs(**overrides)).returning(WorldHeritage)
        result = await session.execute(stmt)
        heritage = result.scalar_one()
        await session.commit()
        return heritage


async def create_heritages(n: int, **overrides: Any) -> None:
    async with SessionLocal() as session:
        await session.execute(insert(WorldHeritage), [heritage_attrs(**overrides) for _ in range(n)])
        await session.commit()


def make_client(ip: str = "203.0.113.10") -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(ip, 50000))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with make_client() as c:
        yield c


__all__ = ["asyncio", "create_heritage", "create_heritages", "make_client"]
