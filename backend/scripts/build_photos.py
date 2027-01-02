"""Build the frontend's `photos.json` from the Wikimedia Commons files chosen in `photos.csv`.

    uv run python scripts/build_photos.py

Looks up each file's thumbnail, author and licence, and refuses files without a free
licence. `author` in the CSV is for files that name their author only in the page text.
Commons allows linking to its thumbnails, so nothing is uploaded to S3.
"""

import csv
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHOICES = ROOT / "backend/data/unesco/photos.csv"
OUTPUT = ROOT / "app/frontend/data/photos.json"
API = "https://commons.wikimedia.org/w/api.php"
FREE = re.compile(r"^(CC0|CC BY(-SA)? [\d.]+|Public domain|PDM|No restrictions|KOGL Type 1|Attribution|GFDL|FAL)", re.I)


def query(titles: list[str]) -> dict:
    params = {
        "action": "query", "format": "json", "formatversion": 2, "titles": "|".join(titles), "redirects": 1,
        "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 500,
        "iiextmetadatafilter": "Artist|Attribution|LicenseShortName|LicenseUrl",
    }  # fmt: skip
    request = urllib.request.Request(
        f"{API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "world-heritage-photo-credits/1.0"}
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)["query"]
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 30) + 5)
    raise AssertionError("unreachable")


def plain(value: str) -> str:
    value = re.sub(r"<style.*?</style>", "", value, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value))).strip(" ,")


def author(meta: dict[str, str]) -> str:
    """Some authors are whole sentences: keep the name, and never publish an email address."""
    value = plain(meta.get("Attribution") or meta.get("Artist") or "")
    if m := re.search(r"No machine-readable author provided\. (.+?) assumed", value):
        value = m.group(1)
    value = re.sub(r"(Email Address - )?\S+@\S+", "", value)
    value = re.sub(r"^(Name - |Foto: |Photo by )|\s*(, Lizenz: | or alternatively ).*$", "", value)
    return value.strip(" ,") or "unknown"


def main() -> None:
    with CHOICES.open(encoding="utf-8", newline="") as f:
        choices = [(r["unique_number"], f"File:{r['commons_file']}", r["author"]) for r in csv.DictReader(f)]
    titles = sorted({title for _, title, _ in choices})
    pages: dict[str, dict] = {}
    renamed: dict[str, str] = {}
    for i in range(0, len(titles), 40):
        result = query(titles[i : i + 40])
        renamed |= {r["from"]: r["to"] for key in ("normalized", "redirects") for r in result.get(key, [])}
        pages |= {page["title"]: page for page in result["pages"]}
        time.sleep(2)

    photos, problems = {}, []
    for number, title, known_author in choices:
        while title in renamed:
            title = renamed[title]
        info = (pages.get(title, {}).get("imageinfo") or [None])[0]
        if info is None:
            problems.append(f"{number}: {title} not found")
            continue
        meta = {key: value["value"] for key, value in info["extmetadata"].items()}
        license_name = plain(meta.get("LicenseShortName", ""))
        if not FREE.match(license_name):
            problems.append(f"{number}: {title} has licence {license_name!r}")
            continue
        photos[number] = {
            "src": info["thumburl"].split("?")[0],
            "page": info["descriptionurl"],
            "author": known_author or author(meta),
            "license": license_name,
            "license_url": meta.get("LicenseUrl") or None,
        }
    lines = ",\n".join(f"  {json.dumps(n)}: {json.dumps(p, ensure_ascii=False)}" for n, p in photos.items())
    OUTPUT.write_text(f"{{\n{lines}\n}}\n", encoding="utf-8")
    print(f"{len(photos)} photos written to {OUTPUT}")
    print("\n".join(problems))


if __name__ == "__main__":
    main()
