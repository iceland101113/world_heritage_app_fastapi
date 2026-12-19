"""Statistics in the service layer (shared with the future MCP tools)."""

from app.db import SessionLocal
from app.services import heritages
from tests.conftest import create_heritage


async def seed():
    await create_heritage(category="Cultural", date_inscribed=2007, danger=0)
    await create_heritage(category="Natural", date_inscribed=1981, danger=1)
    await create_heritage(
        category="Cultural",
        date_inscribed=1979,
        states_name_en="France",
        states_name_fr="France",
        states_name_zh="法國",
        region_en="Europe and North America",
    )


async def test_count_by_country():
    await seed()
    async with SessionLocal() as session:
        assert await heritages.count_by(session, "country") == [
            {"key": "Australia", "count": 2},
            {"key": "France", "count": 1},
        ]
        assert (await heritages.count_by(session, "country", locale="zh-TW"))[0] == {"key": "澳洲", "count": 2}


async def test_count_by_category_region_and_year():
    await seed()
    async with SessionLocal() as session:
        assert await heritages.count_by(session, "category") == [
            {"key": "Cultural", "count": 2},
            {"key": "Natural", "count": 1},
        ]
        assert [r["key"] for r in await heritages.count_by(session, "region")] == [
            "Asia and the Pacific",
            "Europe and North America",
        ]
        assert [r["key"] for r in await heritages.count_by(session, "date_inscribed")] == [1979, 1981, 2007]


async def test_count_by_with_filters():
    await seed()
    async with SessionLocal() as session:
        result = await heritages.count_by(session, "country", filters=heritages.HeritageFilters(category="Cultural"))
    assert result == [{"key": "Australia", "count": 1}, {"key": "France", "count": 1}]


async def test_summary():
    await seed()
    async with SessionLocal() as session:
        assert await heritages.summary(session) == {
            "total": 3,
            "countries": 2,
            "in_danger": 1,
            "by_category": {"Cultural": 2, "Natural": 1},
        }
