"""Port of spec/requests/public/api/v1/heritages_spec.rb (+ Rails-compat edge cases)."""

import pytest

from tests.conftest import create_heritage, create_heritages

PATH = "/public/api/v1/heritages"


async def test_index_shape(client):
    heritage = await create_heritage()
    json = (await client.get(PATH)).json()
    assert set(json) == {"total_pages", "current_page", "data"}
    assert [h["id"] for h in json["data"]] == [heritage.id]


async def test_show(client):
    heritage = await create_heritage()
    json = (await client.get(f"{PATH}/{heritage.id}")).json()
    assert json["id"] == heritage.id
    assert json["name_en"] == "test heritage"


async def test_show_404(client):
    response = await client.get(f"{PATH}/0")
    assert response.status_code == 404
    assert response.json() == {"error": "Not Found"}


async def test_record_json_matches_rails(client):
    heritage = await create_heritage(
        unique_number=154, longitude="145.9333333", latitude="-16.7833333", area_hectares="34870000.00"
    )
    json = (await client.get(f"{PATH}/{heritage.id}")).json()
    assert list(json) == [
        "id", "unique_number", "name_en", "name_fr", "short_description_en", "short_description_fr",
        "justification_en", "justification_fr", "date_inscribed", "secondary_dates", "danger",
        "longitude", "latitude", "area_hectares", "criteria_txt", "category", "states_name_en",
        "states_name_fr", "region_en", "region_fr", "created_at", "updated_at", "name_zh",
        "states_name_zh", "short_description_zh", "region_zh",
    ]  # fmt: skip
    assert json["longitude"] == "145.9333333"
    assert json["latitude"] == "-16.7833333"
    assert json["area_hectares"] == "34870000.0"
    assert json["justification_en"] is None
    ms = heritage.created_at.microsecond // 1000
    assert json["created_at"] == heritage.created_at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms:03d}Z"


# --- pagination ----------------------------------------------------------------


@pytest.fixture
async def thirty():
    await create_heritages(30)


async def test_defaults_to_page_1_with_25_results(client, thirty):
    json = (await client.get(PATH)).json()
    assert (json["current_page"], json["total_pages"], len(json["data"])) == (1, 2, 25)


async def test_returns_requested_page_and_page_size(client, thirty):
    json = (await client.get(PATH, params={"page": 3, "per_page": 10})).json()
    assert (json["current_page"], json["total_pages"], len(json["data"])) == (3, 3, 10)


async def test_returns_empty_page_past_the_end(client, thirty):
    json = (await client.get(PATH, params={"page": 5})).json()
    assert json["current_page"] == 5
    assert json["data"] == []


async def test_caps_per_page_at_100(client, thirty):
    await create_heritages(80)
    json = (await client.get(PATH, params={"per_page": 1000})).json()
    assert len(json["data"]) == 100
    assert json["total_pages"] == 2


@pytest.mark.parametrize(
    "params,current_page,size",
    [
        ({"page": "abc"}, 1, 25),
        ({"page": "0"}, 1, 25),
        ({"page": "-3"}, 1, 25),
        ({"page": "2abc"}, 2, 5),
        ({"per_page": "abc"}, 1, 25),
        ({"per_page": "-5"}, 1, 25),
        ({"per_page": " 5"}, 1, 25),
        ({"per_page": "7abc"}, 1, 7),
        ({"per_page": "0"}, 1, 25),  # Rails raises (500) here; we fall back to the default
    ],
)
async def test_malformed_paging_params_behave_like_kaminari(client, thirty, params, current_page, size):
    response = await client.get(PATH, params=params)
    assert response.status_code == 200
    json = response.json()
    assert json["current_page"] == current_page
    assert len(json["data"]) == size


async def test_total_pages_is_zero_without_data(client):
    assert (await client.get(PATH)).json() == {"total_pages": 0, "current_page": 1, "data": []}


# --- filters -------------------------------------------------------------------


@pytest.fixture
async def sites():
    sydney = await create_heritage(
        category="Cultural", date_inscribed=2007, states_name_en="Australia", region_en="Asia and the Pacific"
    )
    reef = await create_heritage(
        category="Natural", date_inscribed=1981, states_name_en="Australia", region_en="Asia and the Pacific"
    )
    versailles = await create_heritage(
        category="Cultural", date_inscribed=1979, states_name_en="France", region_en="Europe and North America"
    )
    return {"sydney": sydney.id, "reef": reef.id, "versailles": versailles.id}


async def ids_for(client, params):
    return sorted(h["id"] for h in (await client.get(PATH, params=params)).json()["data"])


@pytest.mark.parametrize(
    "params,expected",
    [
        ({"category": "Cultural"}, ["sydney", "versailles"]),
        ({"date_inscribed": 1981}, ["reef"]),
        ({"states_name_en": "Australia"}, ["sydney", "reef"]),
        ({"region_en": "Europe and North America"}, ["versailles"]),
        ({"category": "Cultural", "states_name_en": "Australia"}, ["sydney"]),
        ({"category": "Mixed"}, []),
        ({"name_en": "nothing matches this"}, ["sydney", "reef", "versailles"]),
        ({"date_inscribed": "1981abc"}, ["reef"]),
        ({"date_inscribed": "abc"}, []),
        ({"date_inscribed": ""}, []),
        ({"date_inscribed": "99999999999"}, []),
        ({"category": ""}, []),
    ],
)
async def test_filters(client, sites, params, expected):
    assert await ids_for(client, params) == sorted(sites[name] for name in expected)
