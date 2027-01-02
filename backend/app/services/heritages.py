"""Query and statistics logic shared by the REST routers (and, later, MCP tools).

Nothing in here knows about HTTP: functions take an AsyncSession and plain
values and return plain Python data.
"""

import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Select, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import COLUMN_NAMES, WorldHeritage
from app.rails_compat import INT8_MAX, INT8_MIN, cast_integer_param, ruby_to_i

LOCALES = ("en", "fr", "zh-TW")
DEFAULT_LOCALE = "en"
# zh-TW is stored in the *_zh columns.
COLUMN_SUFFIX = {"en": "en", "fr": "fr", "zh-TW": "zh"}

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100


def heritage_to_dict(heritage: WorldHeritage) -> dict[str, Any]:
    """The API's columns, in table order (Rails' `as_json` of the record)."""
    return {name: getattr(heritage, name) for name in COLUMN_NAMES}


# --- Internal API: list used by the map --------------------------------------


@dataclass(frozen=True)
class DataVersion:
    count: int
    max_updated_at: datetime | None

    @property
    def token(self) -> str:
        ts = self.max_updated_at.isoformat() if self.max_updated_at else "none"
        return f"{self.count}-{ts}"


async def data_version(session: AsyncSession) -> DataVersion:
    """Cheap fingerprint of the table; changes whenever an import runs."""
    row = (
        await session.execute(select(func.count(), func.max(WorldHeritage.updated_at)).select_from(WorldHeritage))
    ).one()
    return DataVersion(count=row[0], max_updated_at=row[1])


async def list_for_map(session: AsyncSession, locale: str) -> dict[str, list[dict[str, Any]]]:
    """Payload of GET /api/v1/world_heritages for one locale.

    Selects only the columns the frontend needs. Row order, and the order and
    de-duplication of countries / regions, follow the Rails controller
    (`WorldHeritage.all`, then Ruby's `uniq`). Ordered by id, because without
    ORDER BY Postgres moves every updated row to the end.
    """
    suffix = COLUMN_SUFFIX[locale]
    t = WorldHeritage.__table__.c
    stmt = (
        select(
            t[f"name_{suffix}"],
            t[f"short_description_{suffix}"],
            t[f"states_name_{suffix}"],
            t[f"region_{suffix}"],
            t.longitude,
            t.latitude,
            t.unique_number,
            t.category,
        )
        .where(t.listed)
        .order_by(t.id)
    )
    rows = (await session.execute(stmt)).all()

    data = [
        {
            "name": name,
            "short_description": short_description,
            "country": country,
            "region": region,
            "longitude": longitude,
            "latitude": latitude,
            "unique_number": unique_number,
            "category": category,
        }
        for name, short_description, country, region, longitude, latitude, unique_number, category in rows
    ]
    countries = list(dict.fromkeys((item["country"], item["region"]) for item in data))
    regions = list(dict.fromkeys(item["region"] for item in data))
    return {
        "data": data,
        "countries": [{"name": name, "region": region} for name, region in countries],
        "regions": [{"name": name} for name in regions],
    }


# --- Single record ------------------------------------------------------------


async def get_heritage(session: AsyncSession, raw_id: str) -> WorldHeritage | None:
    """`WorldHeritage.find(params[:id])`: "12abc" finds 12, "abc" finds nothing."""
    heritage_id = cast_integer_param(raw_id, INT8_MIN, INT8_MAX)
    if heritage_id is None:
        return None
    return await session.get(WorldHeritage, heritage_id)


# --- Public API: filtering + pagination ----------------------------------------


@dataclass(frozen=True)
class HeritageFilters:
    category: str | None = None
    date_inscribed: str | None = None
    states_name_en: str | None = None
    region_en: str | None = None


@dataclass(frozen=True)
class Page:
    total_pages: int
    current_page: int
    items: list[WorldHeritage]


def _per_page(raw: str | None) -> int:
    """Kaminari's `per(params[:per_page])` with `max_paginates_per 100`.

    Missing, negative or non-numeric values keep the default (25); values over
    100 are capped. Rails raises (HTTP 500) for per_page=0; we use the default.
    """
    if raw is None or not re.search(r"^\d", raw, re.MULTILINE):
        return DEFAULT_PER_PAGE
    n = ruby_to_i(raw)
    if n <= 0:
        return DEFAULT_PER_PAGE
    return min(n, MAX_PER_PAGE)


def _apply_filters(stmt: Select, filters: HeritageFilters) -> Select:
    c = WorldHeritage.__table__.c
    stmt = stmt.where(c.listed)
    for name in ("category", "states_name_en", "region_en"):
        value = getattr(filters, name)
        if value is not None:
            stmt = stmt.where(c[name] == value)
    if filters.date_inscribed is not None:
        year = cast_integer_param(filters.date_inscribed)
        stmt = stmt.where(c.date_inscribed == year) if year is not None else stmt.where(false())
    return stmt


async def paginate(
    session: AsyncSession,
    filters: HeritageFilters,
    page: str | None = None,
    per_page: str | None = None,
) -> Page:
    """`WorldHeritage.where(filters).page(page).per(per_page)` (kaminari)."""
    limit = _per_page(per_page)
    page_index = max(ruby_to_i(page) - 1, 0)
    offset = page_index * limit

    total = (
        await session.execute(_apply_filters(select(func.count()).select_from(WorldHeritage), filters))
    ).scalar_one()

    items: list[WorldHeritage] = []
    if offset <= INT8_MAX:
        stmt = _apply_filters(select(WorldHeritage), filters).order_by(WorldHeritage.id).limit(limit).offset(offset)
        items = list((await session.execute(stmt)).scalars())

    return Page(total_pages=math.ceil(total / limit), current_page=page_index + 1, items=items)


# --- Statistics (for the planned MCP tools) -------------------------------------

Dimension = Literal["country", "region", "category", "date_inscribed"]


def _dimension_column(dimension: Dimension, locale: str):
    c = WorldHeritage.__table__.c
    suffix = COLUMN_SUFFIX[locale]
    return {
        "country": c[f"states_name_{suffix}"],
        "region": c[f"region_{suffix}"],
        "category": c.category,
        "date_inscribed": c.date_inscribed,
    }[dimension]


async def count_by(
    session: AsyncSession,
    dimension: Dimension,
    locale: str = DEFAULT_LOCALE,
    filters: HeritageFilters | None = None,
) -> list[dict[str, Any]]:
    """Number of heritage sites per country / region / category / year inscribed.

    Sorted by count (descending), then key; years are sorted chronologically.
    """
    col = _dimension_column(dimension, locale)
    n = func.count().label("count")
    stmt = select(col.label("key"), n).group_by(col)
    stmt = _apply_filters(stmt, filters or HeritageFilters())
    stmt = stmt.order_by(col) if dimension == "date_inscribed" else stmt.order_by(n.desc(), col)
    return [{"key": key, "count": count} for key, count in (await session.execute(stmt)).all()]


async def summary(session: AsyncSession) -> dict[str, Any]:
    """Overall totals: sites, countries, sites per category, sites in danger."""
    c = WorldHeritage.__table__.c
    total, countries, in_danger = (
        await session.execute(
            select(
                func.count(),
                func.count(c.states_name_en.distinct()),
                func.count().filter(c.danger == 1),
            ).where(c.listed)
        )
    ).one()
    return {
        "total": total,
        "countries": countries,
        "in_danger": in_danger,
        "by_category": {row["key"]: row["count"] for row in await count_by(session, "category")},
    }
