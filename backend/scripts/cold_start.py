"""Cold start: time from launching the server process to its first 200 response.

    uv run python scripts/cold_start.py --runs 3 -- <server command...>

The URL polled is --url (default /public/api/v1/heritages on --port). Also
reports the first /api/v1/world_heritages response time (empty caches) and
the server's memory (phys_footprint on macOS, RSS elsewhere).
"""

import argparse
import os
import signal
import subprocess
import time

import httpx


def _footprint_kb(pid: int) -> int | None:
    """macOS: phys_footprint (RSS there undercounts compressed memory)."""
    try:
        out = subprocess.run(["footprint", "-p", str(pid)], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return None
    for line in out.splitlines():
        if "phys_footprint:" in line:
            value, unit = line.split(":")[1].split()[:2]
            return int(float(value) * {"KB": 1, "MB": 1024, "GB": 1024 * 1024}[unit])
    return None


def rss_mb(pid: int) -> float:
    # Memory of the process tree (uvicorn / puma may fork).
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss="], capture_output=True, text=True).stdout
    rows = [tuple(map(int, line.split())) for line in out.splitlines() if line.strip()]
    tree, total = {pid}, 0
    changed = True
    while changed:
        changed = False
        for p, pp, _ in rows:
            if pp in tree and p not in tree:
                tree.add(p)
                changed = True
    for p, _, rss in rows:
        if p in tree:
            total += _footprint_kb(p) or rss
    return total / 1024


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    cmd = args.cmd[1:] if args.cmd and args.cmd[0] == "--" else args.cmd
    base = f"http://127.0.0.1:{args.port}"

    for run in range(1, args.runs + 1):
        t0 = time.perf_counter()
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            while True:
                try:
                    r = httpx.get(base + "/public/api/v1/heritages", timeout=5)
                    if r.status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                if time.perf_counter() - t0 > 120:
                    raise SystemExit("server did not start")
                time.sleep(0.05)
            ready = time.perf_counter() - t0
            rss_idle = rss_mb(proc.pid)
            t1 = time.perf_counter()
            httpx.get(base + "/api/v1/world_heritages", params={"locale": "en"}, timeout=60)
            first_index = (time.perf_counter() - t1) * 1000
            for loc in ("fr", "zh-TW"):
                httpx.get(base + "/api/v1/world_heritages", params={"locale": loc}, timeout=60)
            rss_after = rss_mb(proc.pid)
            print(
                f"run {run}: ready in {ready:.2f}s, first index {first_index:.0f} ms, "
                f"memory {rss_idle:.0f} MB idle / {rss_after:.0f} MB after 3 locales"
            )
        finally:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=30)
            time.sleep(1)


if __name__ == "__main__":
    main()
