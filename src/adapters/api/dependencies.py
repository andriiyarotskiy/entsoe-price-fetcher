from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.db.repository import PriceRepository
from src.adapters.db.session import get_db_session
from src.adapters.entsoe.client import EntsoEClient
from src.application.fetch_day_ahead_prices import FetchDayAheadPricesUseCase


def get_entsoe_client() -> EntsoEClient:
    return EntsoEClient()


async def get_price_repository(
    session: AsyncSession = Depends(get_db_session),
) -> PriceRepository:
    return PriceRepository(session)


async def get_fetch_use_case(
    client: EntsoEClient = Depends(get_entsoe_client),
    repository: PriceRepository = Depends(get_price_repository),
) -> FetchDayAheadPricesUseCase:
    return FetchDayAheadPricesUseCase(client, repository)
