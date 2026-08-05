from abc import ABC, abstractmethod
from datetime import datetime

from src.domain.entities import DayAheadPrice


class EntsoEClientPort(ABC):
    """Fetches day-ahead prices for one market and UTC range as domain objects.

    HTTP and XML concerns stay behind this port; the application layer only
    ever deals with DayAheadPrice.
    """

    @abstractmethod
    async def fetch_day_ahead_prices(
        self,
        country_code: str,
        period_start: datetime,
        period_end: datetime,
    ) -> list[DayAheadPrice]: ...


class PriceRepositoryPort(ABC):
    @abstractmethod
    async def upsert_many(self, prices: list[DayAheadPrice]) -> None: ...

    @abstractmethod
    async def get_prices(
        self,
        country_code: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[DayAheadPrice]: ...
