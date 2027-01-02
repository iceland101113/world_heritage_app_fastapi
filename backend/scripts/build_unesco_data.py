"""Build `data/unesco/sites.json` from UNESCO's open dataset whc001 (CC BY-SA 4.0).

    uv run python scripts/build_unesco_data.py            # download the current dataset
    uv run python scripts/build_unesco_data.py whc001.json  # use a downloaded export

`python -m app.cli update-heritages` reads the committed file, never the network,
so what was reviewed in a dry run is exactly what gets applied.
"""

import csv
import json
import re
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

URL = "https://data.unesco.org/api/explore/v2.1/catalog/datasets/whc001/exports/json"
DATA_DIR = Path(__file__).resolve().parents[1] / "data/unesco"

CRITERIA = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x")


def criteria(site: dict) -> str | None:
    """The dataset never contains criterion (vi); recover it from the justification text."""
    found = set(re.findall(r"\(([ivx]+)\)", site["criteria_txt"] or ""))
    if re.search(r"Criterion \(vi\)", site["justification_en"] or ""):
        found.add("vi")
    return "".join(f"({c})" for c in CRITERIA if c in found) or None


def justification(site: dict) -> str | None:
    """Only the criteria part of the statement, which is what the existing records hold."""
    m = re.search(
        r"(Criterion \([ivx]+\).*?)\s*(?:Statement of )?(?:Integrity|Authenticity)\b",
        site["justification_en"] or "",
        re.S,
    )
    return m.group(1) if m else None


def position(site: dict, overrides: dict) -> tuple[float | None, float | None]:
    """A point on the site. For a serial site the dataset's point is the average of
    its parts (often in the sea), so take the part closest to it."""
    if site["id_no"] in overrides:
        return overrides[site["id_no"]]["latitude"], overrides[site["id_no"]]["longitude"]
    point = site["geo_point_2d"]
    if not point:
        return None, None
    parts = [
        (c["latitude"], c["longitude"])
        for c in json.loads(site["components_list"] or "[]")
        if c.get("latitude") is not None and c.get("longitude") is not None
    ]
    parts = parts or [(point["lat"], point["lon"])]
    return min(parts, key=lambda p: (p[0] - point["lat"]) ** 2 + (p[1] - point["lon"]) ** 2)


def main() -> None:
    if len(sys.argv) > 1:
        raw = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    else:
        with urllib.request.urlopen(URL, timeout=120) as response:
            raw = json.load(response)
    with (DATA_DIR / "id_map.csv").open(encoding="utf-8", newline="") as f:
        known = {row["id_no"] for row in csv.DictReader(f)}
    overrides = json.loads((DATA_DIR / "positions.json").read_text(encoding="utf-8"))

    sites = []
    for s in sorted(raw, key=lambda s: int(s["id_no"])):
        latitude, longitude = position(s, overrides)
        site = {
            "id_no": int(s["id_no"]),
            "name_en": s["name_en"],
            "name_fr": s["name_fr"],
            "short_description_en": s["short_description_en"],
            "short_description_fr": s["short_description_fr"],
            "date_inscribed": int(s["date_inscribed"]),
            "secondary_dates": s["secondary_dates"],
            "danger": int(s["danger"] == "true"),
            "latitude": latitude,
            "longitude": longitude,
            "area_hectares": s["area_hectares"],
            "criteria_txt": criteria(s),
            "category": s["category"],
            "states": sorted(s["states_names"]),
            "region": s["region"],
        }
        if s["id_no"] not in known:  # existing records keep their own justification
            site["justification_en"] = justification(s)
        sites.append(site)

    lines = ",\n".join(json.dumps(site, ensure_ascii=False) for site in sites)
    header = json.dumps({"source": URL, "license": "CC BY-SA 4.0", "retrieved": f"{datetime.now(UTC):%Y-%m-%d}"})
    (DATA_DIR / "sites.json").write_text(f'{header[:-1]}, "sites": [\n{lines}\n]}}\n', encoding="utf-8")
    print(f"{len(sites)} sites written to {DATA_DIR / 'sites.json'}")


if __name__ == "__main__":
    main()
