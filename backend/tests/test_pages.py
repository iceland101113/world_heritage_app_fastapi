"""Page part of spec/requests/locale_spec.rb, plus the Vite tags and static files."""

import json
import re
from html import unescape
from pathlib import Path

import pytest

from app.main import app
from app.vite import ManifestNotFound, ViteAssets
from tests.conftest import create_heritage

MANIFEST = {
    "_popper-abc.js": {"file": "assets/popper-abc.js"},
    "_vue-def.js": {"file": "assets/vue-def.js", "css": ["assets/vue-def.css"]},
    "app/frontend/entrypoints/application.js": {
        "file": "assets/application-123.js",
        "isEntry": True,
        "imports": ["_popper-abc.js"],
        "css": ["assets/application-123.css"],
    },
    "app/frontend/entrypoints/home.js": {
        "file": "assets/home-456.js",
        "isEntry": True,
        "imports": ["_vue-def.js", "_popper-abc.js"],
        "css": ["assets/home-456.css"],
    },
    "app/frontend/entrypoints/api_docs.js": {
        "file": "assets/api_docs-789.js",
        "isEntry": True,
        "imports": ["_vue-def.js"],
    },
}


def write_manifest(public_dir: Path) -> None:
    path = public_dir / "vite" / ".vite" / "manifest.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(MANIFEST))


@pytest.fixture(autouse=True)
def built_assets(tmp_path):
    """Render pages against a fake `yarn build` output."""
    write_manifest(tmp_path)
    original = app.state.vite
    app.state.vite = ViteAssets(tmp_path)
    yield
    app.state.vite = original


def rails_data(response) -> dict:
    match = re.search(r'<div id="app" data-railsData="([^"]*)"', response.text)
    assert match, response.text
    return json.loads(unescape(match.group(1)))


@pytest.mark.parametrize("path", ["/", "/home/index", "/api_docs/index"])
async def test_renders_page_with_default_locale(client, path):
    response = await client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert rails_data(response) == {"locale_params": "en"}


@pytest.mark.parametrize("locale", ["en", "fr", "zh-TW"])
async def test_passes_locale_to_the_page(client, locale):
    response = await client.get("/", params={"locale": locale})
    assert rails_data(response) == {"locale_params": locale}


async def test_data_attribute_is_html_escaped_json(client):
    response = await client.get("/")
    assert 'data-railsData="{&#34;locale_params&#34;:&#34;en&#34;}"' in response.text


async def test_remembers_the_chosen_locale(client):
    await client.get("/", params={"locale": "fr"})
    assert rails_data(await client.get("/api_docs/index")) == {"locale_params": "fr"}


async def test_keeps_remembered_locale_for_unsupported_locale(client):
    await client.get("/", params={"locale": "zh-TW"})
    response = await client.get("/", params={"locale": "xx"})
    assert response.status_code == 200
    assert rails_data(response) == {"locale_params": "zh-TW"}


async def test_falls_back_to_default_for_unsupported_locale(client):
    response = await client.get("/", params={"locale": "xx"})
    assert response.status_code == 200
    assert rails_data(response) == {"locale_params": "en"}


async def test_page_locale_is_used_by_the_internal_api(client):
    await create_heritage()
    await client.get("/", params={"locale": "fr"})
    response = await client.get("/api/v1/world_heritages")
    assert response.json()["data"][0]["name"] == "patrimoine test"


@pytest.mark.parametrize(
    ("locale", "home", "api_document"),
    [("en", "Home", "API Document"), ("fr", "Home", "API Document"), ("zh-TW", "首頁", "API 文件")],
)
async def test_navbar_text_is_localised(client, locale, home, api_document):
    html = (await client.get("/", params={"locale": locale})).text
    assert f'<a class="nav-link" href="/">{home}</a>' in html
    assert f'<a class="nav-link" href="/api_docs/index">{api_document}</a>' in html
    for href, label in [("/?locale=en", "English"), ("/?locale=fr", "French"), ("/?locale=zh-TW", "繁體中文")]:
        assert f'<a class="dropdown-item" href="{href}">{label}</a>' in html


async def test_home_includes_built_assets(client):
    html = (await client.get("/")).text
    assert '<link rel="stylesheet" href="/vite/assets/application-123.css">' in html
    assert '<script type="module" crossorigin src="/vite/assets/application-123.js"></script>' in html
    assert '<link rel="stylesheet" href="/vite/assets/home-456.css">' in html
    assert '<link rel="stylesheet" href="/vite/assets/vue-def.css">' in html
    assert '<script type="module" crossorigin src="/vite/assets/home-456.js"></script>' in html
    assert '<link rel="modulepreload" href="/vite/assets/popper-abc.js">' in html
    assert "@vite/client" not in html
    assert "api_docs-789.js" not in html


async def test_api_docs_includes_its_entrypoint(client):
    html = (await client.get("/api_docs/index")).text
    assert "/vite/assets/api_docs-789.js" in html
    assert "home-456.js" not in html


async def test_dev_server_tags(client):
    app.state.vite = ViteAssets(Path("/nonexistent"), "http://localhost:3036/")
    html = (await client.get("/")).text
    assert '<script type="module" crossorigin src="http://localhost:3036/vite/@vite/client"></script>' in html
    assert 'src="http://localhost:3036/vite/app/frontend/entrypoints/application.js"' in html
    assert 'src="http://localhost:3036/vite/app/frontend/entrypoints/home.js"' in html


def test_missing_manifest_explains_how_to_build(tmp_path):
    with pytest.raises(ManifestNotFound, match="yarn build"):
        ViteAssets(tmp_path / "empty").entry_tags("home")


def test_entry_missing_from_manifest(tmp_path):
    with pytest.raises(ManifestNotFound, match="not in"):
        ViteAssets(tmp_path).entry_tags("missing")


async def test_serves_public_files(client):
    response = await client.get("/robots.txt")
    assert response.status_code == 200
    assert "robots.txt" in response.text


async def test_unknown_path_is_404(client):
    assert (await client.get("/no/such/page")).status_code == 404


async def test_api_404_is_unchanged(client):
    response = await client.get("/api/v1/world_heritages/999")
    assert response.status_code == 404
    assert response.json() == {"error": "Not Found"}


@pytest.mark.parametrize("path", ["/", "/api_docs/index"])
@pytest.mark.parametrize(
    ("locale", "source"), [("en", "Data source"), ("fr", "Source des données"), ("zh-TW", "資料來源")]
)
async def test_credits_unesco_and_the_licence(client, path, locale, source):
    html = (await client.get(path, params={"locale": locale})).text
    assert source in html
    assert "https://data.unesco.org/explore/dataset/whc001/" in html
    assert "https://creativecommons.org/licenses/by-sa/4.0/" in html
