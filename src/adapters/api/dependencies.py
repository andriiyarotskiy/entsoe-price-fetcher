from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.db.repository import PriceRepository
from src.adapters.db.session import get_db_session
from src.adapters.entsoe.client import EntsoEClient
from src.application.fetch_day_ahead_prices import FetchDayAheadPricesUseCase


def get_entsoe_client(request: Request) -> EntsoEClient:
    # entsoe_http_client is the one AsyncClient created for the app's lifetime
    # (see src/main.py lifespan) - reused across requests for connection
    # pooling rather than opened fresh here.
    http_client = getattr(request.app.state, "entsoe_http_client", None)
    if http_client is None:
        raise RuntimeError(
            "EntsoE HTTP client not initialized — app was not started via lifespan"
        )
    return EntsoEClient(http_client=http_client)


async def get_price_repository(
    session: AsyncSession = Depends(get_db_session),
) -> PriceRepository:
    return PriceRepository(session)


async def get_fetch_use_case(
    client: EntsoEClient = Depends(get_entsoe_client),
    repository: PriceRepository = Depends(get_price_repository),
) -> FetchDayAheadPricesUseCase:
    return FetchDayAheadPricesUseCase(client, repository)
