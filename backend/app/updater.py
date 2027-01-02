"""Update `world_heritages` from the reviewed UNESCO data in `data/unesco/`.

Unlike `importer.py` (which deletes everything first), existing records keep their
`id` and `unique_number`, and their Chinese texts except the revisions in
`revisions_zh.json`. Records are matched by UNESCO's `id_no`,
never by name; `unique_number` is this site's own number and is not an UNESCO id.

`build_plan` only reads and computes; `apply_plan` writes the plan. Records that
UNESCO no longer lists are marked (`listed` = false), never deleted.
"""

import csv
import hashlib
import html
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import WorldHeritage

DATA_DIR = Path(__file__).resolve().parents[1] / "data/unesco"

# New records get 100000 + id_no: the same number on every run and every database,
# and far from the existing numbers (largest: 2458). Photos are stored by this number.
UNIQUE_NUMBER_OFFSET = 100_000

BACKUP_PREFIX = "world_heritages_backup_"

CRITERIA = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x")


class UpdateError(Exception):
    """The data cannot be updated safely; nothing was written."""


@dataclass(frozen=True)
class UnescoData:
    sites: dict[int, dict[str, Any]]
    id_map: dict[int, tuple[int, str]]  # unique_number -> (id_no, name_en)
    texts_zh: dict[int, dict[str, Any]]
    revisions_zh: dict[int, dict[str, tuple[str, str]]]  # id_no -> {column: (old, new)}
    country_aliases: dict[str, str]
    country_translations: dict[str, tuple[str, str]]  # English -> (French, Chinese)


@dataclass
class Plan:
    total_before: int = 0
    # id -> id_no for existing records that do not have one yet
    id_numbers: dict[int, int] = field(default_factory=dict)
    # (id, id_no, name_en, {column: (old, new)})
    changes: list[tuple[int, int, str, dict[str, tuple[Any, Any]]]] = field(default_factory=list)
    inserts: list[dict[str, Any]] = field(default_factory=list)
    # (id, unique_number, name_en, states_name_en, date_inscribed)
    not_listed: list[tuple] = field(default_factory=list)
    unmatched: list[tuple] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.id_numbers or self.changes or self.inserts)

    @property
    def digest(self) -> str:
        """Identifies exactly these writes, so an approved dry run can be required when applying."""
        content = [sorted(self.id_numbers.items()), self.changes, self.inserts]
        return hashlib.sha256(json.dumps(content, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


def load_data(directory: Path = DATA_DIR) -> UnescoData:
    def read_json(name: str) -> Any:
        return json.loads((directory / name).read_text(encoding="utf-8"))

    with (directory / "id_map.csv").open(encoding="utf-8", newline="") as f:
        id_map = {int(r["unique_number"]): (int(r["id_no"]), r["name_en"]) for r in csv.DictReader(f)}
    countries = read_json("countries.json")
    return UnescoData(
        sites={s["id_no"]: s for s in read_json("sites.json")["sites"]},
        id_map=id_map,
        texts_zh={t["id_no"]: t for t in read_json("translations_zh.json")},
        revisions_zh={
            r["id_no"]: {c: tuple(r[c]) for c in ("name_zh", "short_description_zh") if c in r}
            for r in read_json("revisions_zh.json")
        },
        country_aliases=countries["aliases"],
        country_translations={name: (fr, zh) for name, (fr, zh) in countries["translations"].items()},
    )


# --- Comparing and converting values ---------------------------------------------


def _letters(value: str | None) -> str:
    """Text without markup, entities, spacing and punctuation: what is left is the wording."""
    plain = html.unescape(re.sub(r"<[^>]+>", "", value or ""))
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFC", plain)).lower()


def _decimal(value: Any, scale: int) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)


def _latest_extension(site: dict[str, Any]) -> int | None:
    """Most recent year the site was extended or modified after its inscription."""
    years = [int(y) for y in re.findall(r"\d{4}", site["secondary_dates"] or "")]
    return max((y for y in years if y != site["date_inscribed"]), default=None)


def _criteria(value: str | None) -> set[str]:
    return set(re.findall(r"\(([ivx]+)\)", value or ""))


def _criteria_text(criteria: set[str]) -> str | None:
    return "".join(f"({c})" for c in CRITERIA if c in criteria) or None


def _sort_key(name: str) -> str:
    return unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode().lower()


class _Places:
    """Country and region names in three languages, as the existing records spell them."""

    def __init__(self, records: list[WorldHeritage], data: UnescoData) -> None:
        self.aliases = data.country_aliases
        self.countries = dict(data.country_translations)
        self.regions: dict[str, tuple[str, str]] = {}
        for r in records:
            if r.states_name_en and "," not in r.states_name_en:
                self.countries[r.states_name_en] = (r.states_name_fr, r.states_name_zh)
            if r.region_en and "," not in r.region_en:
                self.regions[r.region_en] = (r.region_fr, r.region_zh)
        self.region_of: dict[str, str] = {}
        for s in data.sites.values():
            if len(s["states"]) == 1:
                self.region_of[self.states(s)[0]] = s["region"]

    def states(self, site: dict[str, Any]) -> list[str]:
        return sorted(self.aliases.get(name, name) for name in site["states"])

    def columns(self, site: dict[str, Any]) -> dict[str, str]:
        states = self.states(site)
        missing = [s for s in states if s not in self.countries]
        if missing:
            raise UpdateError(f"No French/Chinese name for {missing}: add it to data/unesco/countries.json")
        # UNESCO gives one region per site; a site in countries of two regions belongs to both.
        regions = sorted({self.region_of.get(s, site["region"]) for s in states})
        unknown = [r for r in regions if r not in self.regions]
        if unknown:
            raise UpdateError(f"No French/Chinese name for region {unknown}")
        names = [self.countries[s] for s in states]
        if len(names) == 1:
            zh = names[0][1]
        else:
            # Some Chinese names carry a romanisation, e.g. "印度 (Yìndù)"; leave it out of lists.
            zh = ",".join(re.sub(r"\s*\([^()\u4e00-\u9fff]*\)", "", name) for _, name in names)
        return {
            "states_name_en": ",".join(states),
            "states_name_fr": ",".join(sorted((fr for fr, _ in names), key=_sort_key)),
            "states_name_zh": zh,
            "region_en": ",".join(regions),
            "region_fr": ",".join(sorted((self.regions[r][0] for r in regions), key=_sort_key)),
            "region_zh": "、".join(self.regions[r][1] for r in regions),
        }


# --- Planning ----------------------------------------------------------------------


def _changes(
    record: WorldHeritage, site: dict[str, Any], data: UnescoData, places: _Places
) -> dict[str, tuple[Any, Any]]:
    new: dict[str, Any] = {"listed": True}
    # A Chinese text edited since the revision was written is left alone.
    for column, (old, revised) in data.revisions_zh.get(site["id_no"], {}).items():
        if getattr(record, column) == old:
            new[column] = revised
    # Only a change in wording counts: the existing texts contain markup UNESCO has since dropped.
    for column in ("name_en", "name_fr", "short_description_en", "short_description_fr"):
        if site[column] and _letters(site[column]) != _letters(getattr(record, column)):
            new[column] = site[column]
    new["danger"] = site["danger"]
    new["category"] = site["category"]
    new["date_inscribed"] = site["date_inscribed"]
    new["secondary_dates"] = _latest_extension(site)
    if site["area_hectares"]:
        new["area_hectares"] = _decimal(site["area_hectares"], 2)
    # Criterion (vi) is missing from the dataset, so the existing record decides about it.
    old_criteria = _criteria(record.criteria_txt)
    criteria = (_criteria(site["criteria_txt"]) - {"vi"}) | (old_criteria & {"vi"})
    if criteria != old_criteria:
        new["criteria_txt"] = _criteria_text(criteria)
    if set((record.states_name_en or "").split(",")) != set(places.states(site)):
        new.update(places.columns(site))
    # Coordinates stay: the dataset has the average of a site's parts, often off the site.
    return {c: (getattr(record, c), v) for c, v in new.items() if getattr(record, c) != v}


def _new_record(site: dict[str, Any], data: UnescoData, places: _Places) -> dict[str, Any]:
    id_no = site["id_no"]
    zh = data.texts_zh.get(id_no)
    if zh is None:
        raise UpdateError(f"No Chinese text for {id_no} {site['name_en']}: add it to translations_zh.json")
    if site["latitude"] is None or site["longitude"] is None:
        raise UpdateError(f"No coordinates for {id_no} {site['name_en']}: add them to positions.json")
    return {
        "id_no": id_no,
        "unique_number": UNIQUE_NUMBER_OFFSET + id_no,
        "name_en": site["name_en"],
        "name_fr": site["name_fr"],
        "name_zh": zh["name_zh"],
        "short_description_en": site["short_description_en"],
        "short_description_fr": site["short_description_fr"],
        "short_description_zh": zh["short_description_zh"],
        "justification_en": site.get("justification_en"),
        "date_inscribed": site["date_inscribed"],
        "secondary_dates": _latest_extension(site),
        "danger": site["danger"],
        "longitude": _decimal(site["longitude"], 7),
        "latitude": _decimal(site["latitude"], 7),
        "area_hectares": _decimal(site["area_hectares"], 2),
        "criteria_txt": site["criteria_txt"],
        "category": site["category"],
        **places.columns(site),
    }


async def build_plan(session: AsyncSession, data: UnescoData) -> Plan:
    records = list((await session.execute(select(WorldHeritage).order_by(WorldHeritage.id))).scalars())
    places = _Places(records, data)
    plan = Plan(total_before=len(records))
    seen: set[int] = set()

    for r in records:
        summary = (r.id, r.unique_number, r.name_en, r.states_name_en, r.date_inscribed)
        id_no = r.id_no
        if id_no is None:
            # The name guards against a database whose numbers mean something else.
            mapped = data.id_map.get(r.unique_number)
            if mapped is None or _letters(mapped[1]) != _letters(r.name_en):
                plan.unmatched.append(summary)
                continue
            id_no = mapped[0]
            plan.id_numbers[r.id] = id_no
        if id_no in seen:
            raise UpdateError(f"Two records have UNESCO number {id_no}")
        seen.add(id_no)
        site = data.sites.get(id_no)
        if site is None:
            plan.not_listed.append(summary)
            if r.listed:
                plan.changes.append((r.id, id_no, r.name_en, {"listed": (True, False)}))
        elif changes := _changes(r, site, data, places):
            plan.changes.append((r.id, id_no, r.name_en, changes))

    new_sites = sorted(
        (s for id_no, s in data.sites.items() if id_no not in seen), key=lambda s: (s["date_inscribed"], s["id_no"])
    )
    plan.inserts = [_new_record(s, data, places) for s in new_sites]
    taken = {r.unique_number for r in records} & {r["unique_number"] for r in plan.inserts}
    if taken:
        raise UpdateError(f"unique_number already in use: {sorted(taken)}")
    return plan


# --- Writing -------------------------------------------------------------------------


async def apply_plan(session: AsyncSession, plan: Plan) -> str | None:
    """Write the plan inside the caller's transaction. Returns the backup table's name."""
    if plan.unmatched:
        raise UpdateError(f"{len(plan.unmatched)} records have no UNESCO number; nothing was written")
    if plan.is_empty:
        return None
    now = datetime.now(UTC).replace(tzinfo=None)
    backup = f"{BACKUP_PREFIX}{now:%Y%m%d%H%M%S}"
    await session.execute(text(f"CREATE TABLE {backup} AS TABLE world_heritages"))

    # Numbering a record does not change its content, so `updated_at` stays.
    for record_id, id_no in plan.id_numbers.items():
        await session.execute(update(WorldHeritage).where(WorldHeritage.id == record_id).values(id_no=id_no))
    for record_id, _, _, changes in plan.changes:
        values = {column: new for column, (_, new) in changes.items()}
        await session.execute(
            update(WorldHeritage).where(WorldHeritage.id == record_id).values(**values, updated_at=now)
        )
    for values in plan.inserts:
        await session.execute(insert(WorldHeritage).values(**values, created_at=now, updated_at=now))
    return backup


async def update_heritages(
    session: AsyncSession, data: UnescoData, *, apply: bool = False, expect: str | None = None
) -> tuple[Plan, str | None]:
    """Plan the update and, with `apply`, write it: all of it or nothing."""
    async with session.begin():
        if apply:  # nobody else writes between reading and updating; readers are not blocked
            await session.execute(text("LOCK TABLE world_heritages IN SHARE ROW EXCLUSIVE MODE"))
        plan = await build_plan(session, data)
        if not apply:
            return plan, None
        if expect is not None and expect != plan.digest:
            raise UpdateError(f"The plan is {plan.digest}, not the approved {expect}; nothing was written")
        return plan, await apply_plan(session, plan)


async def restore_backup(session: AsyncSession, backup: str) -> int:
    """Put back the contents of a backup table. Returns the number of records."""
    if not re.fullmatch(BACKUP_PREFIX + r"\d{14}", backup):
        raise UpdateError(f"Not a backup table: {backup}")
    columns = ", ".join(c.name for c in WorldHeritage.__table__.columns)
    async with session.begin():
        if (await session.execute(text("SELECT to_regclass(:name)"), {"name": backup})).scalar() is None:
            raise UpdateError(f"Table {backup} does not exist")
        await session.execute(delete(WorldHeritage))
        result = await session.execute(
            text(f"INSERT INTO world_heritages ({columns}) SELECT {columns} FROM {backup} ORDER BY id")
        )
        return result.rowcount


# --- Report ----------------------------------------------------------------------------


def _short(value: Any) -> str:
    s = re.sub(r"\s+", " ", str(value))
    return s if len(s) <= 90 else s[:87] + "..."


def report(plan: Plan) -> str:
    lines = [
        f"Records now: {plan.total_before}; after the update: {plan.total_before + len(plan.inserts)}, "
        f"of which listed: {plan.total_before + len(plan.inserts) - len(plan.not_listed)}",
        f"New: {len(plan.inserts)}; changed: {len(plan.changes)}; "
        f"no longer listed: {len(plan.not_listed)}; unmatched: {len(plan.unmatched)}; "
        f"UNESCO number filled in: {len(plan.id_numbers)}",
        f"Plan: {plan.digest}",
    ]
    for title, rows in (
        ("No longer on UNESCO's list (kept, but left out of lists and counts)", plan.not_listed),
        ("Unmatched (must be resolved before applying)", plan.unmatched),
    ):
        if rows:
            lines += ["", f"== {title}"]
            lines += [f"id {i}, number {n}: {name} ({country}, {year})" for i, n, name, country, year in rows]
    if plan.inserts:
        lines += ["", "== New"]
        lines += [
            f"{r['date_inscribed']} UNESCO {r['id_no']}, number {r['unique_number']}: {r['name_en']} | {r['name_zh']}"
            f" | {r['states_name_en']}{' | in danger' if r['danger'] else ''}"
            for r in plan.inserts
        ]
    if plan.changes:
        lines += ["", "== Changed"]
        for record_id, id_no, name, changes in plan.changes:
            lines.append(f"id {record_id}, UNESCO {id_no}: {name}")
            lines += [f"    {column}: {_short(old)} -> {_short(new)}" for column, (old, new) in changes.items()]
    return "\n".join(lines)
