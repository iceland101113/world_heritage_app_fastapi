"""CSV import (replaces `rake import_word_heritages:v2_run`).

Same behaviour as the rake task: delete every record, then insert one record
per CSV row, printing `w <unique_number> finished` or
`w <unique_number> failed for <error>` and carrying on after a bad row.
Difference: the whole import runs in one transaction (one savepoint per row),
so the site never serves a half-empty table while it runs.
"""

import csv
import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import WorldHeritage
from app.rails_compat import INT4_MAX, INT4_MIN, ruby_to_i

DEFAULT_CSV = "world_heritages_list_v2.csv"

STRING_COLUMNS = (
    "name_en", "name_fr", "name_zh",
    "short_description_en", "short_description_fr", "short_description_zh",
    "justification_en", "justification_fr",
    "criteria_txt", "category",
    "states_name_en", "states_name_fr", "states_name_zh",
    "region_en", "region_fr", "region_zh",
)  # fmt: skip
INTEGER_COLUMNS = ("unique_number", "date_inscribed", "secondary_dates", "danger")
DECIMAL_COLUMNS = {"longitude": (10, 7), "latitude": (10, 7), "area_hectares": (12, 2)}

_DECIMAL_PREFIX = re.compile(r"\A\s*[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")


def _integer(value: str) -> int:
    """ActiveModel::Type::Integer: `to_i`, and a RangeError for int4 overflow."""
    n = ruby_to_i(value)
    if not INT4_MIN <= n <= INT4_MAX:
        raise ValueError(f"{n} is out of range for ActiveModel::Type::Integer with limit 4 bytes")
    return n


def _decimal(value: str, precision: int, scale: int) -> Decimal:
    """ActiveModel::Type::Decimal: `to_d`, rounded half-up to the column's scale."""
    m = _DECIMAL_PREFIX.match(value)
    d = Decimal(m.group(0).strip()) if m else Decimal(0)
    d = d.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)
    if d.adjusted() >= precision - scale:
        raise ValueError(f"numeric field overflow: {value} does not fit numeric({precision},{scale})")
    return d


def row_to_values(row: dict[str, str]) -> dict[str, Any]:
    """CSV row -> column values. Empty cells become NULL (as Ruby's CSV gives nil)."""

    def cell(name: str) -> str | None:
        value = row.get(name)
        return value if value not in (None, "") else None

    values: dict[str, Any] = {name: cell(name) for name in STRING_COLUMNS}
    for name in INTEGER_COLUMNS:
        raw = cell(name)
        values[name] = _integer(raw) if raw is not None else None
    for name, (precision, scale) in DECIMAL_COLUMNS.items():
        raw = cell(name)
        values[name] = _decimal(raw, precision, scale) if raw is not None else None
    now = datetime.now(UTC).replace(tzinfo=None)
    values["created_at"] = values["updated_at"] = now
    return values


async def import_csv(session: AsyncSession, path: Path, log: Callable[[str], None] = print) -> tuple[int, int]:
    """Replace all records with the CSV's rows. Returns (imported, failed)."""
    imported = failed = 0
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    async with session.begin():
        await session.execute(delete(WorldHeritage))
        for row in rows:
            try:
                values = row_to_values(row)
                async with session.begin_nested():
                    await session.execute(insert(WorldHeritage).values(**values))
            except Exception as e:  # noqa: BLE001 - same as the rake task: log and continue
                failed += 1
                log(f"w {row.get('unique_number')} failed for {e}")
            else:
                imported += 1
                log(f"w {values['unique_number']} finished")
    return imported, failed
