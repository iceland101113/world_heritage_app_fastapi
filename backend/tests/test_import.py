"""Port of spec/tasks/import_word_heritages_spec.rb."""

import shutil
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select

from app.cli import main as cli_main
from app.db import SessionLocal
from app.importer import import_csv
from app.models import WorldHeritage
from tests.conftest import create_heritage

FIXTURE = Path(__file__).resolve().parents[2] / "spec/fixtures/files/world_heritages_list_v2.csv"


async def run_import(tmp_path: Path) -> str:
    path = tmp_path / "world_heritages_list_v2.csv"
    shutil.copy(FIXTURE, path)
    lines: list[str] = []
    async with SessionLocal() as session:
        await import_csv(session, path, log=lines.append)
    return "\n".join(lines)


async def by_unique_number(n: int) -> WorldHeritage:
    async with SessionLocal() as session:
        return (await session.execute(select(WorldHeritage).where(WorldHeritage.unique_number == n))).scalar_one()


async def test_imports_every_valid_row_with_all_columns(tmp_path):
    output = await run_import(tmp_path)
    assert "w 154 finished" in output
    assert "w 83 finished" in output

    reef = await by_unique_number(154)
    expected = {
        "name_en": "Great Barrier Reef",
        "name_fr": "Grande Barrière",
        "name_zh": "大堡礁",
        "short_description_en": "The world's largest reef.",
        "short_description_zh": "世界最大的珊瑚礁。",
        "justification_en": "Outstanding example.",
        "justification_fr": "Exemple exceptionnel.",
        "date_inscribed": 1981,
        "danger": 0,
        "longitude": Decimal("145.9333333"),
        "latitude": Decimal("-16.7833333"),
        "area_hectares": Decimal("34870000"),
        "criteria_txt": "(vii)(viii)(ix)(x)",
        "category": "Natural",
        "states_name_en": "Australia",
        "states_name_fr": "Australie",
        "states_name_zh": "澳洲",
        "region_en": "Asia and the Pacific",
        "region_fr": "Asie et Pacifique",
        "region_zh": "亞太地區",
    }
    assert {k: getattr(reef, k) for k in expected} == expected

    versailles = await by_unique_number(83)
    assert versailles.secondary_dates == 2007
    assert versailles.justification_en is None


async def test_logs_a_bad_row_and_carries_on(tmp_path):
    output = await run_import(tmp_path)
    assert "w 99999999999 failed for" in output
    async with SessionLocal() as session:
        numbers = (await session.execute(select(WorldHeritage.unique_number))).scalars().all()
    assert sorted(numbers) == [83, 154]


async def test_replaces_existing_records(tmp_path):
    await create_heritage(unique_number=1)
    await run_import(tmp_path)
    async with SessionLocal() as session:
        assert (await session.execute(select(func.count()).select_from(WorldHeritage))).scalar_one() == 2
        gone = select(WorldHeritage).where(WorldHeritage.unique_number == 1)
        assert (await session.execute(gone)).first() is None


def test_cli_reads_the_csv_from_the_current_directory(tmp_path, monkeypatch, capsys):
    # The CLI runs its own event loop, like the rake task runs on its own.
    shutil.copy(FIXTURE, tmp_path / "world_heritages_list_v2.csv")
    monkeypatch.chdir(tmp_path)
    cli_main(["import-heritages"])
    out = capsys.readouterr().out
    assert "w 154 finished" in out
    assert "Imported 2 heritages (1 failed)" in out
