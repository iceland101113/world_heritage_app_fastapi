"""API part of spec/requests/locale_spec.rb (the page parts move over in Stage 2)."""

from tests.conftest import create_heritage

PATH = "/api/v1/world_heritages"


async def names(client, **params):
    return [h["name"] for h in (await client.get(PATH, params=params)).json()["data"]]


async def test_defaults_to_english(client):
    await create_heritage()
    assert await names(client) == ["test heritage"]


async def test_remembers_the_chosen_locale(client):
    await create_heritage()
    await client.get("/public/api/v1/heritages", params={"locale": "fr"})
    assert await names(client) == ["patrimoine test"]


async def test_keeps_remembered_locale_for_unsupported_locale(client):
    await create_heritage()
    await client.get(PATH, params={"locale": "zh-TW"})
    assert await names(client, locale="xx") == ["測試遺產"]


async def test_falls_back_to_default_for_unsupported_locale(client):
    await create_heritage()
    assert await names(client, locale="xx") == ["test heritage"]


async def test_locales_rails_i18n_knows_but_the_app_does_not_are_ignored(client):
    # rails-i18n makes Rails accept e.g. "de", which then 500s on this endpoint.
    await create_heritage()
    response = await client.get(PATH, params={"locale": "de"})
    assert response.status_code == 200
    assert [h["name"] for h in response.json()["data"]] == ["test heritage"]
