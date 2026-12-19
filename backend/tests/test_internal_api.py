"""Port of spec/requests/api/v1/world_heritages_spec.rb (+ caching)."""

import gzip
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.db import SessionLocal
from app.models import WorldHeritage
from tests.conftest import create_heritage

PATH = "/api/v1/world_heritages"


async def test_index_returns_200(client):
    await create_heritage()
    response = await client.get(PATH)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json; charset=utf-8"


async def test_show_returns_the_heritage(client):
    heritage = await create_heritage()
    response = await client.get(f"{PATH}/{heritage.id}")
    assert response.status_code == 200
    assert response.json()["unique_number"] == heritage.unique_number


async def test_show_returns_404(client):
    response = await client.get(f"{PATH}/0")
    assert response.status_code == 404
    assert response.json() == {"error": "Not Found"}


@pytest.mark.parametrize("bad_id", ["abc", "99999999999999999999"])
async def test_show_returns_404_for_ids_rails_cannot_find(client, bad_id):
    response = await client.get(f"{PATH}/{bad_id}")
    assert response.status_code == 404
    assert response.json() == {"error": "Not Found"}


async def test_show_casts_the_id_like_rails(client):
    heritage = await create_heritage()
    response = await client.get(f"{PATH}/{heritage.id}abc")
    assert response.json()["id"] == heritage.id


async def test_returns_the_fields_the_frontend_uses(client):
    await create_heritage(unique_number=10, category="Cultural", longitude=151.2, latitude=-33.8)
    json = (await client.get(PATH)).json()
    assert json["data"][0] == {
        "name": "test heritage",
        "short_description": "test short description",
        "country": "Australia",
        "region": "Asia and the Pacific",
        "longitude": "151.2",
        "latitude": "-33.8",
        "unique_number": 10,
        "category": "Cultural",
    }


@pytest.mark.parametrize(
    "locale,name,country,region",
    [
        ("en", "test heritage", "Australia", "Asia and the Pacific"),
        ("fr", "patrimoine test", "Australie", "Asie et Pacifique"),
        ("zh-TW", "測試遺產", "澳洲", "亞太地區"),
    ],
)
async def test_returns_localised_values(client, locale, name, country, region):
    await create_heritage()
    json = (await client.get(PATH, params={"locale": locale})).json()
    heritage = json["data"][0]
    assert (heritage["name"], heritage["country"], heritage["region"]) == (name, country, region)
    assert json["countries"] == [{"name": country, "region": region}]
    assert json["regions"] == [{"name": region}]


async def test_lists_each_country_and_region_once(client):
    await create_heritage()
    await create_heritage()
    await create_heritage(states_name_en="France", region_en="Europe and North America")
    json = (await client.get(PATH)).json()
    assert len(json["data"]) == 3
    assert json["countries"] == [
        {"name": "Australia", "region": "Asia and the Pacific"},
        {"name": "France", "region": "Europe and North America"},
    ]
    assert json["regions"] == [{"name": "Asia and the Pacific"}, {"name": "Europe and North America"}]


async def test_returns_empty_lists_when_there_are_no_heritages(client):
    assert (await client.get(PATH)).json() == {"data": [], "countries": [], "regions": []}


# --- caching ---------------------------------------------------------------


async def test_sends_etag_and_cache_control(client):
    await create_heritage()
    response = await client.get(PATH)
    assert response.headers["etag"].startswith('"')
    assert response.headers["cache-control"] == "private, no-cache"


async def test_returns_304_when_etag_matches(client):
    await create_heritage()
    etag = (await client.get(PATH)).headers["etag"]
    response = await client.get(PATH, headers={"If-None-Match": etag})
    assert response.status_code == 304
    assert response.content == b""
    assert response.headers["etag"] == etag


async def test_etag_differs_per_locale(client):
    await create_heritage()
    en = (await client.get(PATH, params={"locale": "en"})).headers["etag"]
    fr = await client.get(PATH, params={"locale": "fr"}, headers={"If-None-Match": en})
    assert fr.status_code == 200
    assert fr.headers["etag"] != en


async def test_picks_up_new_data_without_restart(client):
    heritage = await create_heritage()
    first = await client.get(PATH)
    async with SessionLocal() as session:
        await session.execute(
            update(WorldHeritage)
            .where(WorldHeritage.id == heritage.id)
            .values(name_en="renamed", updated_at=heritage.updated_at + timedelta(seconds=1))
        )
        await session.commit()
    second = await client.get(PATH, headers={"If-None-Match": first.headers["etag"]})
    assert second.status_code == 200
    assert second.json()["data"][0]["name"] == "renamed"
    assert second.headers["etag"] != first.headers["etag"]


async def test_picks_up_added_rows(client):
    await create_heritage()
    first = await client.get(PATH)
    await create_heritage(states_name_en="France")
    second = await client.get(PATH)
    assert len(second.json()["data"]) == 2
    assert second.headers["etag"] != first.headers["etag"]


async def test_serves_cached_gzip_body(client):
    await create_heritage()
    response = await client.get(PATH, headers={"Accept-Encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"
    # httpx decodes transparently; the body is the same JSON.
    assert response.json()["data"][0]["name"] == "test heritage"


async def test_serves_identity_body_without_gzip(client):
    await create_heritage()
    response = await client.get(PATH, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in response.headers
    assert response.json()["data"][0]["name"] == "test heritage"


async def test_cached_gzip_matches_body():
    from app.services.index_cache import index_cache

    await create_heritage()
    async with SessionLocal() as session:
        version, _ = await index_cache.get(session, "en")
        entry = await index_cache.build(session, "en", version)
    assert gzip.decompress(entry.gzipped) == entry.body
