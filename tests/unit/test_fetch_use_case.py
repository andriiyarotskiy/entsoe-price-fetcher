from collections.abc import Collection
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from src.application.fetch_day_ahead_prices import FetchDayAheadPricesUseCase
from src.domain.entities import DayAheadPrice
from src.domain.markets import MARKETS, Market
from src.domain.ports import EntsoEClientPort, PriceRepositoryPort


class _FakeEntsoEClient(EntsoEClientPort):
    """ABC-backed fake: missing a method would fail with TypeError at
    construction, regardless of mypy strictness - unlike a Protocol, which
    only checks structurally and only where something bothers to type-check
    it (tests/* is exempted from strict mypy in this project)."""

    def __init__(self, failing_countries: Collection[str] = frozenset()):
        self.requested_countries: list[str] = []
        self._failing_countries = failing_countries

    async def fetch_day_ahead_prices(
        self, country_code: str, period_start: datetime, period_end: datetime
    ) -> list[DayAheadPrice]:
        self.requested_countries.append(country_code)
        if country_code in self._failing_countries:
            raise RuntimeError(f"simulated ENTSO-E failure for {country_code}")
        return [
            DayAheadPrice(
                country_code=country_code,
                timestamp=period_start,
                price=Decimal("10"),
                currency=MARKETS[country_code].currency,
                resolution="PT60M",
            )
        ]


class _FakeRepository(PriceRepositoryPort):
    def __init__(self):
        self.stored: list[DayAheadPrice] = []

    async def upsert_many(self, prices: list[DayAheadPrice]) -> None:
        self.stored.extend(prices)

    async def get_prices(
        self,
        country_code: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[DayAheadPrice]:
        return self.stored


async def test_use_case_picks_up_a_newly_registered_market_with_no_code_changes(monkeypatch):
    # The whole Open/Closed claim: registering "FR" is the only change
    # needed anywhere for the use-case to start fetching it.
    monkeypatch.setitem(MARKETS, "FR", Market("FR", ZoneInfo("Europe/Paris"), "EUR"))
    client = _FakeEntsoEClient()
    repository = _FakeRepository()
    use_case = FetchDayAheadPricesUseCase(client, repository)

    results = await use_case.execute(reference_date=date(2026, 7, 1))

    assert "FR" in results
    assert results["FR"].status == "ok"
    assert "FR" in client.requested_countries


async def test_one_markets_failure_does_not_block_the_others():
    client = _FakeEntsoEClient(failing_countries={"PT"})
    repository = _FakeRepository()
    use_case = FetchDayAheadPricesUseCase(client, repository)

    results = await use_case.execute(reference_date=date(2026, 7, 1))

    assert results["PT"].status == "failed"
    assert results["ES"].status == "ok"
    assert results["BE"].status == "ok"
    assert {p.country_code for p in repository.stored} == {"ES", "BE"}
