"""Latency benchmark for the API endpoints (run against Rails and FastAPI).

    uv run python scripts/benchmark.py http://127.0.0.1:8000 [-n 300] [--label fastapi]

Sequential requests over one keep-alive connection, each with a unique
X-Forwarded-For so the rate limit does not interfere. Prints p50 / p95 / mean
in milliseconds per scenario, plus response size.
"""

import argparse
import itertools
import random
import statistics
import time

import httpx

_ip = itertools.count(1)


def xff() -> dict[str, str]:
    n = next(_ip)
    return {"X-Forwarded-For": f"198.19.{n // 250 % 250}.{n % 250 + 1}"}


def pct(values: list[float], p: float) -> float:
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("-n", type=int, default=300)
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    with httpx.Client(base_url=args.base, timeout=60) as c:
        ids = [
            h["id"] for h in c.get("/public/api/v1/heritages", params={"per_page": 100}, headers=xff()).json()["data"]
        ]
        etag = c.get("/api/v1/world_heritages", params={"locale": "en"}, headers=xff()).headers.get("etag")

        scenarios: list[tuple[str, callable]] = [
            (
                "internal index (gzip)",
                lambda: ("/api/v1/world_heritages", {"locale": "en"}, {"Accept-Encoding": "gzip"}),
            ),
            (
                "internal index (identity)",
                lambda: ("/api/v1/world_heritages", {"locale": "en"}, {"Accept-Encoding": "identity"}),
            ),
            ("public index page 1", lambda: ("/public/api/v1/heritages", None, {})),
            ("public index filter+page", lambda: ("/public/api/v1/heritages", {"category": "Cultural", "page": 3}, {})),
            ("public index per_page=100", lambda: ("/public/api/v1/heritages", {"per_page": 100, "page": 2}, {})),
            ("internal show", lambda: (f"/api/v1/world_heritages/{random.choice(ids)}", None, {})),
            ("public show", lambda: (f"/public/api/v1/heritages/{random.choice(ids)}", None, {})),
        ]
        if etag:
            scenarios.insert(
                2,
                (
                    "internal index 304",
                    lambda: (
                        "/api/v1/world_heritages",
                        {"locale": "en"},
                        {"If-None-Match": etag, "Accept-Encoding": "gzip"},
                    ),
                ),
            )

        print(f"## {args.label or args.base}  (n={args.n} per scenario)")
        print(f"{'scenario':28} {'p50 ms':>8} {'p95 ms':>8} {'mean ms':>8} {'status':>7} {'bytes':>9}")
        for name, make in scenarios:
            for _ in range(10):  # warm-up
                path, params, headers = make()
                c.get(path, params=params, headers={**headers, **xff()})
            times: list[float] = []
            status = size = 0
            for _ in range(args.n):
                path, params, headers = make()
                t0 = time.perf_counter()
                r = c.get(path, params=params, headers={**headers, **xff()})
                times.append((time.perf_counter() - t0) * 1000)
                status = r.status_code
                size = int(r.headers.get("content-length", len(r.content)))
            print(
                f"{name:28} {pct(times, 0.5):8.2f} {pct(times, 0.95):8.2f} {statistics.mean(times):8.2f} {status:>7} {size:>9}"
            )


if __name__ == "__main__":
    main()
