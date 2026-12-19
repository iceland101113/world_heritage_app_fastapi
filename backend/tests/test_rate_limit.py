"""Port of spec/requests/rack_attack_spec.rb."""

import limits.storage.memory as memory_storage
import pytest

from tests.conftest import make_client

LIMIT = 1000
PATH = "/public/api/v1/heritages"


class FakeClock:
    def __init__(self, now: float) -> None:
        self.now = now

    def time(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock(1_800_000_000.0)
    monkeypatch.setattr(memory_storage, "time", fake)
    return fake


async def hit(ip: str, times: int = 1) -> list[int]:
    async with make_client(ip) as client:
        return [(await client.get(PATH)).status_code for _ in range(times)]


async def test_allows_1000_requests_then_429(clock):
    assert set(await hit("1.2.3.4", LIMIT)) == {200}
    async with make_client("1.2.3.4") as client:
        response = await client.get(PATH)
    assert response.status_code == 429
    assert response.text == "Retry later\n"


async def test_counts_each_ip_separately(clock):
    await hit("1.2.3.4", LIMIT)
    assert await hit("1.2.3.4") == [429]
    assert await hit("5.6.7.8") == [200]


async def test_allows_requests_again_after_5_minutes(clock):
    await hit("1.2.3.4", LIMIT)
    assert await hit("1.2.3.4") == [429]
    clock.now += 5 * 60
    assert await hit("1.2.3.4") == [200]


async def test_uses_x_forwarded_for_behind_a_trusted_proxy(clock):
    # Like Rack::Request#ip on Fly: the peer is Fly's private proxy address.
    async with make_client("fdaa::1") as client:
        for _ in range(LIMIT):
            await client.get(PATH, headers={"X-Forwarded-For": "198.51.100.7"})
        blocked = await client.get(PATH, headers={"X-Forwarded-For": "198.51.100.7"})
        other = await client.get(PATH, headers={"X-Forwarded-For": "198.51.100.8"})
    assert (blocked.status_code, other.status_code) == (429, 200)


async def test_ignores_x_forwarded_for_from_untrusted_peers(clock):
    async with make_client("203.0.113.5") as client:
        for i in range(LIMIT):
            await client.get(PATH, headers={"X-Forwarded-For": f"10.0.0.{i % 200}"})
        response = await client.get(PATH, headers={"X-Forwarded-For": "198.51.100.9"})
    assert response.status_code == 429
