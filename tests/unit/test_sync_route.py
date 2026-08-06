import pytest
from fastapi import HTTPException

from src.adapters.api.v1.routes import sync_prices
from src.application.fetch_day_ahead_prices import FetchDayAheadPricesUseCase

from .test_fetch_use_case import _FakeEntsoEClient, _FakeRepository


async def test_sync_returns_502_when_every_market_fails():
    client = _FakeEntsoEClient(failing_countries={"ES", "PT", "BE"})
    use_case = FetchDayAheadPricesUseCase(client, _FakeRepository())

    with pytest.raises(HTTPException) as exc_info:
        await sync_prices(use_case)

    assert exc_info.value.status_code == 502
    assert set(exc_info.value.detail.keys()) == {"ES", "PT", "BE"}
    assert all(v["status"] == "failed" for v in exc_info.value.detail.values())


async def test_sync_returns_200_when_only_some_markets_fail():
    client = _FakeEntsoEClient(failing_countries={"PT"})
    use_case = FetchDayAheadPricesUseCase(client, _FakeRepository())

    response = await sync_prices(use_case)

    assert response["PT"].status == "failed"
    assert response["ES"].status == "ok"
    assert response["BE"].status == "ok"
