from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query

from src.adapters.db.repository import PriceRepository
from src.application.fetch_day_ahead_prices import FetchDayAheadPricesUseCase
from src.domain.markets import to_local

from ..dependencies import get_fetch_use_case, get_price_repository
from .schemas import DayAheadPriceOut, FetchResultOut

router = APIRouter(prefix="/prices", tags=["prices"])


def _require_aware(value: datetime | None, param_name: str) -> None:
    """Reject naive datetimes instead of letting them be silently
    interpreted as UTC by the database driver - a caller who meant a local
    market time (e.g. Portugal without an offset) would otherwise get a
    wrong, unflagged result."""
    if value is not None and value.tzinfo is None:
        raise HTTPException(
            status_code=422,
            detail=f"{param_name} must include a UTC offset (e.g. '+01:00' or 'Z')",
        )


@router.post("/sync")
async def sync_prices(
    use_case: FetchDayAheadPricesUseCase = Depends(get_fetch_use_case),
) -> dict[str, FetchResultOut]:
    """Fetch and store the previous month's day-ahead prices for every registered market."""
    results = await use_case.execute()
    response = {
        country_code: FetchResultOut(status=result.status, detail=result.detail)
        for country_code, result in results.items()
    }
    if response and all(result.status == "failed" for result in response.values()):
        # Every market failed - nothing was synced this run (e.g. ENTSO-E is
        # down or unreachable). A 200 here would tell callers the sync
        # succeeded, so surface it as an upstream failure instead.
        raise HTTPException(
            status_code=502,
            detail={code: result.model_dump() for code, result in response.items()},
        )
    return response


tzinfo_example = ZoneInfo("Europe/Madrid")
example_start_time = datetime(2026, 7, 1, tzinfo=tzinfo_example)
example_end_time = datetime(2026, 8, 1, tzinfo=tzinfo_example)


@router.get("", response_model=list[DayAheadPriceOut])
async def list_prices(
    country_code: str | None = Query(
        None, json_schema_extra={"example": "ES"}, description="ISO 3166-1 alpha-2 country code"
    ),
    start: datetime | None = Query(
        None,
        json_schema_extra={"example": example_start_time},
        description="Start of the time range (inclusive). Must include a UTC offset.",
    ),
    end: datetime | None = Query(
        None,
        description="End of the time range (exclusive). Must include a UTC offset.",
        json_schema_extra={"example": example_end_time},
    ),
    repository: PriceRepository = Depends(get_price_repository),
) -> list[DayAheadPriceOut]:
    """Read stored prices, optionally filtered by country and/or time range."""
    _require_aware(start, "start")
    _require_aware(end, "end")
    prices = await repository.get_prices(country_code, start, end)
    return [
        DayAheadPriceOut(
            country_code=price.country_code,
            timestamp=to_local(price.timestamp, price.country_code),
            price=price.price,
            currency=price.currency,
            resolution=price.resolution,
        )
        for price in prices
    ]
