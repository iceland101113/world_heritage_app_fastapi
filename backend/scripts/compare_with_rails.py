"""Compare every API response of Rails and FastAPI running on the same database.

    # Rails on :3000 and FastAPI on :8000, both pointing at the same DB, then:
    uv run python scripts/compare_with_rails.py [--rails URL] [--fastapi URL]

Each request uses a fresh cookie jar (so session locale does not leak between
cases) and a unique X-Forwarded-For address from 127.0.0.1, so neither
server's 1000-requests-per-5-minutes limit kicks in. JSON bodies are compared
after parsing (key order included) together with the HTTP status.
Exits non-zero when anything differs.
"""

import argparse
import asyncio
import itertools
import json
import sys
from typing import Any

import httpx

_ip = itertools.count(1)


def next_ip() -> str:
    n = next(_ip)
    return f"198.18.{n // 250 % 250}.{n % 250 + 1}"


async def fetch(client: httpx.AsyncClient, base: str, path: str, params: dict | None) -> tuple[int, Any]:
    r = await client.get(base + path, params=params, headers={"X-Forwarded-For": next_ip()})
    try:
        body = r.json(object_pairs_hook=lambda pairs: pairs)  # keep key order
    except json.JSONDecodeError:
        body = r.text[:200]
    return r.status_code, body


def diff(a: Any, b: Any, path: str = "$") -> list[str]:
    if isinstance(a, list) and isinstance(b, list):
        is_obj = all(isinstance(x, tuple) for x in a + b)
        if is_obj and a and isinstance(a[0], tuple):
            ka, kb = [k for k, _ in a], [k for k, _ in b]
            if ka != kb:
                return [f"{path}: keys differ {ka} vs {kb}"]
            out: list[str] = []
            for (k, va), (_, vb) in zip(a, b, strict=True):
                out += diff(va, vb, f"{path}.{k}")
            return out
        if len(a) != len(b):
            return [f"{path}: length {len(a)} vs {len(b)}"]
        out = []
        for i, (va, vb) in enumerate(zip(a, b, strict=True)):
            out += diff(va, vb, f"{path}[{i}]")
            if len(out) > 5:
                break
        return out
    if type(a) is not type(b) or a != b:
        return [f"{path}: {a!r} vs {b!r}"]
    return []


def cases(ids: list[int], total_pages_100: int) -> list[tuple[str, str, dict | None]]:
    c: list[tuple[str, str, dict | None]] = []
    # Internal API
    c.append(("internal index (default locale)", "/api/v1/world_heritages", None))
    for loc in ("en", "fr", "zh-TW", "xx"):
        c.append((f"internal index locale={loc}", "/api/v1/world_heritages", {"locale": loc}))
    # Public API: every record through pagination
    for p in range(1, total_pages_100 + 2):
        c.append((f"public index per_page=100 page={p}", "/public/api/v1/heritages", {"per_page": 100, "page": p}))
    for params in (
        None,
        {"page": 2},
        {"page": 3, "per_page": 10},
        {"per_page": 1000},
        {"page": "abc"},
        {"page": "0"},
        {"page": "-1"},
        {"page": "2abc"},
        {"per_page": "abc"},
        {"per_page": "-5"},
        {"per_page": "7abc"},
        {"page": 999},
        {"category": "Cultural"},
        {"category": "Natural", "page": 2},
        {"category": "Mixed", "per_page": 50},
        {"category": ""},
        {"date_inscribed": 1981},
        {"date_inscribed": "1981abc"},
        {"date_inscribed": "abc"},
        {"date_inscribed": ""},
        {"date_inscribed": "99999999999"},
        {"states_name_en": "France"},
        {"states_name_en": "Japan", "category": "Cultural"},
        {"region_en": "Europe and North America", "page": 3},
        {"region_en": "Africa", "date_inscribed": 1979},
        {"name_en": "ignored"},
        {"locale": "fr"},
    ):
        c.append((f"public index {params}", "/public/api/v1/heritages", params))
    # Show: every record on both APIs, plus not-found / cast cases
    for i in ids:
        c.append((f"internal show {i}", f"/api/v1/world_heritages/{i}", None))
        c.append((f"public show {i}", f"/public/api/v1/heritages/{i}", None))
    for raw in ("0", "abc", "99999999999999999999", f"{ids[0]}abc"):
        c.append((f"internal show {raw!r}", f"/api/v1/world_heritages/{raw}", None))
        c.append((f"public show {raw!r}", f"/public/api/v1/heritages/{raw}", None))
    return c


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rails", default="http://127.0.0.1:3000")
    ap.add_argument("--fastapi", default="http://127.0.0.1:8000")
    args = ap.parse_args()

    async with httpx.AsyncClient(timeout=60) as probe:
        first = (
            await probe.get(
                args.rails + "/public/api/v1/heritages",
                params={"per_page": 100},
                headers={"X-Forwarded-For": next_ip()},
            )
        ).json()
        ids: list[int] = []
        for p in range(1, first["total_pages"] + 1):
            page = (
                await probe.get(
                    args.rails + "/public/api/v1/heritages",
                    params={"per_page": 100, "page": p},
                    headers={"X-Forwarded-For": next_ip()},
                )
            ).json()
            ids += [h["id"] for h in page["data"]]

    all_cases = cases(ids, first["total_pages"])
    failures = 0
    sem = asyncio.Semaphore(8)

    async def run(name: str, path: str, params: dict | None) -> tuple[str, list[str]]:
        async with sem:
            async with httpx.AsyncClient(timeout=60) as a, httpx.AsyncClient(timeout=60) as b:
                (sa, ba), (sb, bb) = await asyncio.gather(
                    fetch(a, args.rails, path, params), fetch(b, args.fastapi, path, params)
                )
        problems = [f"status {sa} vs {sb}"] if sa != sb else []
        return name, problems + diff(ba, bb)

    results = await asyncio.gather(*(run(*c) for c in all_cases))
    for name, problems in results:
        if problems:
            failures += 1
            print(f"DIFF  {name}")
            for p in problems[:5]:
                print(f"      {p}")
    print(
        f"\n{len(all_cases)} cases, {len(all_cases) - failures} identical, {failures} different "
        f"({len(ids)} records checked on both show endpoints)"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
