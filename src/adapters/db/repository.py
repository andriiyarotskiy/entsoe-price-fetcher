import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.db.models import DayAheadPriceModel
from src.domain.entities import DayAheadPrice
from src.domain.ports import PriceRepositoryPort

logger = logging.getLogger(__name__)


class PriceRepository(PriceRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert_many(self, prices: list[DayAheadPrice]) -> None:
        if not prices:
            return

        # A single INSERT ... ON CONFLICT cannot update the same row twice,
        # so guard against duplicate (country_code, timestamp) keys within
        # one batch (observed as a real possibility - see parser.py). Keep
        # the last occurrence, which is the latest as returned by the API.
        deduped: dict[tuple[str, datetime], DayAheadPrice] = {}
        for price in prices:
            key = (price.country_code, price.timestamp)
            if key in deduped:
                logger.warning(
                    "Duplicate price for %s at %s within one batch; keeping the last one", *key
                )
            deduped[key] = price

        rows = [
            {
                "country_code": p.country_code,
                "timestamp": p.timestamp,
                "price": p.price,
                "currency": p.currency,
                "resolution": p.resolution,
            }
            for p in deduped.values()
        ]

        stmt = insert(DayAheadPriceModel).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["country_code", "timestamp"],
            set_={
                "price": stmt.excluded.price,
                "currency": stmt.excluded.currency,
                "resolution": stmt.excluded.resolution,
            },
        )
        await self._session.execute(stmt)
        await self._session.commit()

    async def get_prices(
        self,
        country_code: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[DayAheadPrice]:
        query = select(DayAheadPriceModel)
        if country_code is not None:
            query = query.where(DayAheadPriceModel.country_code == country_code)
        if start is not None:
            query = query.where(DayAheadPriceModel.timestamp >= start)
        if end is not None:
            query = query.where(DayAheadPriceModel.timestamp < end)
        query = query.order_by(DayAheadPriceModel.country_code, DayAheadPriceModel.timestamp)

        result = await self._session.execute(query)
        return [
            DayAheadPrice(
                country_code=row.country_code,
                timestamp=row.timestamp,
                price=row.price,
                currency=row.currency,
                resolution=row.resolution,
            )
            for row in result.scalars().all()
        ]
