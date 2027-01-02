"""`update-heritages`: existing ids survive, runs are repeatable, failures leave nothing behind."""

from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, text

from app import updater
from app.cli import main as cli_main
from app.db import SessionLocal, engine
from app.models import WorldHeritage
from app.services.heritages import count_by, summary
from app.updater import UnescoData, UpdateError, load_data, restore_backup, update_heritages
from tests.conftest import create_heritage

LONG_AGO = datetime(2024, 1, 1)


def site(id_no: int, **overrides: Any) -> dict[str, Any]:
    return {
        "id_no": id_no,
        "name_en": f"Site {id_no}",
        "name_fr": f"Bien {id_no}",
        "short_description_en": "New text",
        "short_description_fr": "Nouveau texte",
        "date_inscribed": 2023,
        "secondary_dates": "2023",
        "danger": 0,
        "latitude": 1.5,
        "longitude": 2.5,
        "area_hectares": 10.0,
        "criteria_txt": "(iii)(vi)",
        "category": "Cultural",
        "states": ["Togo"],
        "region": "Africa",
        "justification_en": "Criterion (iii): because",
        **overrides,
    }


def data(*sites: dict[str, Any], revisions_zh: dict | None = None) -> UnescoData:
    return UnescoData(
        sites={s["id_no"]: s for s in sites},
        id_map={7: (1140, "Koutammakou"), 8: (790, "Panamá Viejo")},
        texts_zh={s["id_no"]: {"name_zh": "新遺產", "short_description_zh": "簡介"} for s in sites},
        revisions_zh=revisions_zh or {},
        country_aliases={"Netherlands (Kingdom of the)": "Netherlands"},
        country_translations={"Benin": ("Bénin", "貝寧")},
    )


async def koutammakou(**overrides: Any) -> WorldHeritage:
    return await create_heritage(
        **{
            "unique_number": 7,
            "name_en": "<em>Koutammakou</em>",
            "name_fr": "Koutammakou",
            "name_zh": "庫塔馬庫",
            "short_description_en": "Old text",
            "short_description_fr": "Ancien texte",
            "states_name_en": "Togo",
            "states_name_fr": "Togo",
            "states_name_zh": "多哥 (Duōgē)",
            "region_en": "Africa",
            "region_fr": "Afrique",
            "region_zh": "非洲",
            "category": "Cultural",
            "criteria_txt": "(v)(vi)",
            "date_inscribed": 2004,
            "danger": 0,
            "area_hectares": Decimal("50000"),
            "updated_at": LONG_AGO,
            **overrides,
        }
    )


KOUTAMMAKOU = site(
    1140,
    name_en="Koutammakou",
    name_fr="Koutammakou",
    date_inscribed=2004,
    secondary_dates="2004, 2023",
    danger=1,
    area_hectares=271826.0,
    criteria_txt="(v)",
    states=["Togo", "Benin"],
)


@pytest.fixture(autouse=True)
async def no_backup_tables():
    yield
    async with engine.begin() as conn:
        for name in await backup_tables(conn):
            await conn.execute(text(f"DROP TABLE {name}"))


async def backup_tables(conn: Any) -> list[str]:
    query = text("SELECT tablename FROM pg_tables WHERE tablename LIKE 'world\\_heritages\\_backup\\_%'")
    return list((await conn.execute(query)).scalars())


async def run(unesco: UnescoData, **kwargs: Any) -> tuple[updater.Plan, str | None]:
    async with SessionLocal() as session:
        return await update_heritages(session, unesco, **kwargs)


async def rows() -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        return [dict(r) for r in (await conn.execute(text("SELECT * FROM world_heritages ORDER BY id"))).mappings()]


async def test_existing_record_keeps_id_number_and_chinese_text():
    before = await koutammakou()
    await run(data(KOUTAMMAKOU), apply=True)
    (after,) = await rows()
    assert (after["id"], after["unique_number"], after["id_no"]) == (before.id, 7, 1140)
    assert (after["name_zh"], after["short_description_zh"]) == ("庫塔馬庫", "測試簡介")
    assert after["name_en"] == "<em>Koutammakou</em>"  # only the markup differs
    assert (after["longitude"], after["latitude"]) == (before.longitude, before.latitude)
    assert after["short_description_en"] == "New text"
    assert (after["danger"], after["secondary_dates"]) == (1, 2023)
    assert after["area_hectares"] == Decimal("271826.00")
    assert after["criteria_txt"] == "(v)(vi)"  # the dataset lacks (vi)
    assert after["states_name_en"] == "Benin,Togo"
    assert after["states_name_fr"] == "Bénin,Togo"
    assert after["states_name_zh"] == "貝寧,多哥"
    assert after["updated_at"] > LONG_AGO


async def test_unchanged_record_is_only_numbered():
    await koutammakou()
    same = site(
        1140, name_en="Koutammakou", name_fr="Koutammakou", date_inscribed=2004, secondary_dates="2004",
        short_description_en="Old text", short_description_fr=None, area_hectares=None, criteria_txt="(v)",
    )  # fmt: skip
    plan, _ = await run(data(same), apply=True)
    assert plan.changes == []
    (after,) = await rows()
    assert after["id_no"] == 1140
    assert after["updated_at"] == LONG_AGO
    assert after["area_hectares"] == Decimal("50000.00")


async def test_new_site_is_added_with_existing_country_names():
    old = await koutammakou()
    await run(data(KOUTAMMAKOU, site(1758)), apply=True)
    _, new = await rows()
    assert new["id"] > old.id
    assert (new["id_no"], new["unique_number"], new["name_zh"]) == (1758, 101758, "新遺產")
    assert new["states_name_zh"] == "多哥 (Duōgē)"  # same spelling, so the country filter finds both
    assert (new["region_fr"], new["region_zh"]) == ("Afrique", "非洲")
    assert (new["criteria_txt"], new["secondary_dates"]) == ("(iii)(vi)", None)


async def test_second_run_changes_nothing():
    await koutammakou()
    unesco = data(KOUTAMMAKOU, site(1758), site(1759, states=["Benin", "Togo"]))
    await run(unesco, apply=True)
    first = await rows()
    plan, backup = await run(unesco, apply=True)
    assert plan.is_empty and backup is None
    assert await rows() == first


async def test_dry_run_writes_nothing():
    await koutammakou()
    before = await rows()
    plan, backup = await run(data(KOUTAMMAKOU, site(1758)))
    assert (len(plan.changes), len(plan.inserts), backup) == (1, 1, None)
    assert await rows() == before


async def test_failure_half_way_restores_everything(monkeypatch):
    await koutammakou()
    before = await rows()
    original = updater.build_plan

    async def with_bad_last_insert(session, unesco):
        plan = await original(session, unesco)
        plan.inserts[-1]["danger"] = 2**40  # does not fit the column
        return plan

    monkeypatch.setattr(updater, "build_plan", with_bad_last_insert)
    with pytest.raises(Exception, match="int32"):
        await run(data(KOUTAMMAKOU, site(1758), site(1759)), apply=True)
    assert await rows() == before
    async with engine.connect() as conn:
        assert await backup_tables(conn) == []


async def test_site_no_longer_listed_keeps_its_page_but_leaves_lists_and_counts(client):
    gone = await create_heritage(unique_number=8, name_en="Panamá Viejo", danger=1)
    await create_heritage(name_en="Other", id_no=5)
    plan, _ = await run(data(site(5, states=["Australia"], region="Asia and the Pacific")), apply=True)
    assert [r[1] for r in plan.not_listed] == [8]
    again, _ = await run(data(site(5, states=["Australia"], region="Asia and the Pacific")))
    assert again.is_empty

    page = await client.get(f"/public/api/v1/heritages/{gone.id}")
    assert (page.status_code, page.json()["name_en"]) == (200, "Panamá Viejo")
    assert "listed" not in page.json()
    assert len((await client.get("/public/api/v1/heritages")).json()["data"]) == 1
    assert len((await client.get("/api/v1/world_heritages")).json()["data"]) == 1
    async with SessionLocal() as session:
        totals = await summary(session)
        by_country = await count_by(session, "country")
    assert (totals["total"], totals["in_danger"], totals["by_category"]) == (1, 0, {"Cultural": 1})
    assert by_country == [{"key": "Australia", "count": 1}]


async def test_revised_chinese_text_replaces_only_the_text_it_was_written_for():
    await koutammakou()
    revised = {1140: {"name_zh": ("庫塔馬庫", "新名稱"), "short_description_zh": ("已被人改過", "新說明")}}
    await run(data(KOUTAMMAKOU, revisions_zh=revised), apply=True)
    (after,) = await rows()
    assert (after["name_zh"], after["short_description_zh"]) == ("新名稱", "測試簡介")
    plan, _ = await run(data(KOUTAMMAKOU, revisions_zh=revised))
    assert plan.is_empty


@pytest.mark.parametrize("attrs", [{"unique_number": 999}, {"name_en": "Something else"}])
async def test_unmatched_record_stops_the_update(attrs):
    await koutammakou(**attrs)
    before = await rows()
    plan, _ = await run(data(KOUTAMMAKOU))
    assert len(plan.unmatched) == 1
    with pytest.raises(UpdateError, match="nothing was written"):
        await run(data(KOUTAMMAKOU), apply=True)
    assert await rows() == before


async def test_only_the_approved_plan_is_applied():
    await koutammakou()
    plan, _ = await run(data(KOUTAMMAKOU))
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE world_heritages SET danger = 5"))
    with pytest.raises(UpdateError, match="not the approved"):
        await run(data(KOUTAMMAKOU), apply=True, expect=plan.digest)


async def test_region_follows_the_countries_of_a_cross_region_site():
    await koutammakou()
    await create_heritage(
        states_name_en="Netherlands", region_en="Europe", region_fr="Europe", region_zh="歐洲", id_no=1
    )
    sites = (site(1, states=["Netherlands (Kingdom of the)"], region="Europe"), site(1140))
    await run(data(*sites, site(5, states=["Netherlands (Kingdom of the)", "Togo"])), apply=True)
    both = (await rows())[-1]
    assert (both["states_name_en"], both["region_en"], both["region_zh"]) == (
        "Netherlands,Togo",
        "Africa,Europe",
        "非洲、歐洲",
    )


async def test_restore_puts_back_the_previous_contents():
    await koutammakou()
    before = await rows()
    _, backup = await run(data(KOUTAMMAKOU, site(1758)), apply=True)
    async with SessionLocal() as session:
        assert await restore_backup(session, backup) == 1
    assert await rows() == before


@pytest.mark.parametrize("name", ["world_heritages", "world_heritages_backup_20261231000000"])
async def test_restore_refuses_other_or_missing_tables(name):
    await koutammakou()
    async with SessionLocal() as session:
        with pytest.raises(UpdateError):
            await restore_backup(session, name)
    assert len(await rows()) == 1


def test_cli_is_a_dry_run_by_default(capsys, monkeypatch):
    monkeypatch.setattr("app.cli.load_data", data)
    cli_main(["update-heritages"])
    assert "Dry run: nothing was written" in capsys.readouterr().out
    cli_main(["update-heritages", "--apply"])
    assert "Already up to date" in capsys.readouterr().out


def test_cli_reports_an_error_without_a_traceback():
    with pytest.raises(SystemExit, match="Error: Not a backup table"):
        cli_main(["restore-heritages", "world_heritages"])


def test_committed_data_is_complete():
    unesco = load_data()
    new = set(unesco.sites) - {id_no for id_no, _ in unesco.id_map.values()}
    assert new == set(unesco.texts_zh)
    assert all(t["name_zh"] for t in unesco.texts_zh.values())
    assert all(unesco.sites[i]["latitude"] is not None for i in new)
    assert set(unesco.revisions_zh) <= set(unesco.sites) - new
    numbers = {updater.UNIQUE_NUMBER_OFFSET + i for i in unesco.sites}
    assert not numbers & set(unesco.id_map)


async def test_order_does_not_change_when_a_record_is_updated(client):
    first = await create_heritage(name_en="first")
    await create_heritage(name_en="second")
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE world_heritages SET danger = 1 WHERE id = :id"), {"id": first.id})
    public = (await client.get("/public/api/v1/heritages")).json()["data"]
    internal = (await client.get("/api/v1/world_heritages")).json()["data"]
    assert [h["name_en"] for h in public] == [h["name"] for h in internal] == ["first", "second"]
    assert "id_no" not in public[0]
    async with SessionLocal() as session:
        assert (await session.execute(select(WorldHeritage.id_no))).scalars().all() == [None, None]
