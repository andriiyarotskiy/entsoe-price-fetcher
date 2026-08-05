import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime

from pydantic import ValidationError

from src.adapters.entsoe.constants import parse_resolution
from src.domain.entities import DayAheadPrice
from src.domain.markets import MARKETS, Market
from src.domain.ports import EntsoEClientPort, PriceRepositoryPort

logger = logging.getLogger(__name__)


@dataclass
class CountryFetchResult:
    status: str  # "ok" | "failed"
    detail: str


def compute_previous_month_range(
    market: Market, reference_date: date | None = None
) -> tuple[datetime, datetime]:
    """The previous calendar month as a half-open [start, end) UTC range.

    Computed in the market's OWN local civil timezone, then converted to
    UTC - Portugal (WET/WEST) is a different UTC window than Spain/Belgium
    (CET/CEST) for the "same" calendar month. If reference_date is not
    given, "today" is evaluated in that market's own timezone too: right
    around UTC midnight, Lisbon can already be on a different calendar date
    than Madrid/Brussels.
    """
    tz = market.timezone
    today = reference_date if reference_date is not None else datetime.now(tz).date()
    first_of_current_month = today.replace(day=1)

    if first_of_current_month.month == 1:
        prev_year, prev_month = first_of_current_month.year - 1, 12
    else:
        prev_year, prev_month = first_of_current_month.year, first_of_current_month.month - 1

    start_local = datetime(prev_year, prev_month, 1, tzinfo=tz)
    end_local = datetime(first_of_current_month.year, first_of_current_month.month, 1, tzinfo=tz)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


class FetchDayAheadPricesUseCase:
    """Fetches and stores the previous month's day-ahead prices for every
    registered market (src.domain.markets.MARKETS).

    Each market is fetched and persisted independently: one market's
    failure is reported but never blocks the others. Adding a market is a
    registry change (domain/markets.py + adapters/entsoe/constants.py) -
    this class never needs to change.
    """

    def __init__(self, client: EntsoEClientPort, repository: PriceRepositoryPort) -> None:
        self._client = client
        self._repository = repository

    async def execute(self, reference_date: date | None = None) -> dict[str, CountryFetchResult]:
        # The ENTSO-E call per market is independent network I/O, so fetch
        # all markets concurrently. Persisting is NOT parallelized: all
        # markets share one request-scoped AsyncSession, and AsyncSession is
        # not safe for concurrent use (interleaved commits raise
        # IllegalStateChangeError) - so upsert_many runs sequentially below,
        # after every fetch has already completed.
        fetched = await asyncio.gather(
            *(self._fetch_one_market(market, reference_date) for market in MARKETS.values())
        )

        results: dict[str, CountryFetchResult] = {}
        for country_code, outcome in zip(MARKETS.keys(), fetched, strict=True):
            if isinstance(outcome, CountryFetchResult):
                results[country_code] = outcome
            else:
                results[country_code] = await self._store(country_code, *outcome)
        return results

    async def _fetch_one_market(
        self, market: Market, reference_date: date | None
    ) -> CountryFetchResult | tuple[list[DayAheadPrice], datetime, datetime]:
        """Fetch one market's prices from ENTSO-E. Returns a failure result
        directly, or the raw ingredients for _store on success - storage
        itself must stay sequential (see execute)."""
        country_code = market.country_code
        start, end = compute_previous_month_range(market, reference_date)

        try:
            prices = await self._client.fetch_day_ahead_prices(country_code, start, end)
        except ValidationError as exc:
            # A point failed domain validation (e.g. unexpected currency) -
            # a real data-integrity problem, not a mere gap. Don't persist
            # anything for this country this run.
            logger.error("Invalid data for %s [%s, %s): %s", country_code, start, end, exc)
            return CountryFetchResult(status="failed", detail=f"validation error: {exc}")
        except Exception as exc:  # noqa: BLE001 - network/API errors after retries: report, don't crash the whole run
            logger.error("Fetch failed for %s [%s, %s): %s", country_code, start, end, exc)
            return CountryFetchResult(status="failed", detail=str(exc))

        if not prices:
            logger.error("No data returned for %s [%s, %s)", country_code, start, end)
            return CountryFetchResult(status="failed", detail="no data returned by ENTSO-E")

        return prices, start, end

    async def _store(
        self, country_code: str, prices: list[DayAheadPrice], start: datetime, end: datetime
    ) -> CountryFetchResult:
        await self._repository.upsert_many(prices)

        expected_count = int((end - start) / parse_resolution(prices[0].resolution))
        actual_count = len(prices)
        if actual_count < expected_count:
            missing = expected_count - actual_count
            # Real ENTSO-E day-ahead data does have publication gaps (confirmed
            # empirically for all three markets) - this is a known-incomplete
            # success, not a failure: what we did get is validated and stored.
            detail = f"stored {actual_count}/{expected_count} expected points ({missing} missing)"
            logger.warning("%s: %s", country_code, detail)
            return CountryFetchResult(status="ok", detail=detail)

        return CountryFetchResult(status="ok", detail=f"stored {actual_count} points")
