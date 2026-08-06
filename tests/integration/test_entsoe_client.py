from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from src.adapters.entsoe.client import ENTSOE_API_URL, EntsoEClient, EntsoEHttpError

FIXTURE_XML = (Path(__file__).parent.parent / "fixtures" / "be_2026-06.xml").read_text()

START = datetime(2026, 5, 31, 22, tzinfo=UTC)
END = datetime(2026, 6, 30, 22, tzinfo=UTC)


@pytest.fixture
async def client():
    async with httpx.AsyncClient() as http_client:
        yield EntsoEClient(http_client=http_client, api_key="test-key")


@respx.mock
async def test_fetch_success(client):
    respx.get(ENTSOE_API_URL).mock(return_value=httpx.Response(200, text=FIXTURE_XML))

    prices = await client.fetch_day_ahead_prices("BE", START, END)

    assert len(prices) > 0
    assert all(p.country_code == "BE" for p in prices)


@respx.mock
async def test_retries_on_429_then_succeeds(client):
    route = respx.get(ENTSOE_API_URL)
    route.side_effect = [
        httpx.Response(429, text="rate limited"),
        httpx.Response(200, text=FIXTURE_XML),
    ]

    prices = await client.fetch_day_ahead_prices("BE", START, END)

    assert len(prices) > 0
    assert route.call_count == 2


@respx.mock
async def test_400_raises_immediately_without_retrying(client):
    route = respx.get(ENTSOE_API_URL).mock(return_value=httpx.Response(400, text="bad request"))

    with pytest.raises(EntsoEHttpError):
        await client.fetch_day_ahead_prices("BE", START, END)

    assert route.call_count == 1


@respx.mock
async def test_error_message_never_contains_the_api_key(client):
    respx.get(ENTSOE_API_URL).mock(return_value=httpx.Response(400, text="bad request"))

    with pytest.raises(EntsoEHttpError) as exc_info:
        await client.fetch_day_ahead_prices("BE", START, END)

    assert "test-key" not in str(exc_info.value)


@respx.mock
async def test_trims_results_to_the_requested_range(client):
    # The fixture's real data extends slightly past a plain calendar window
    # in places (observed for Portugal); the client must always trim to
    # exactly what was requested regardless of how the source chunks data.
    respx.get(ENTSOE_API_URL).mock(return_value=httpx.Response(200, text=FIXTURE_XML))

    narrow_end = datetime(2026, 6, 1, 22, tzinfo=UTC)
    prices = await client.fetch_day_ahead_prices("BE", START, narrow_end)

    assert prices
    assert all(START <= p.timestamp < narrow_end for p in prices)
