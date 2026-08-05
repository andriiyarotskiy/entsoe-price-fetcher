from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class DayAheadPriceOut(BaseModel):
    """API response shape: timestamp is in the market's own local time.

    Storage is UTC-normalized (see adapters/db); this is the one explicit
    conversion point back to each market's own timezone for API consumers.
    """

    country_code: str
    timestamp: datetime
    price: Decimal
    currency: str
    resolution: str


class FetchResultOut(BaseModel):
    status: str
    detail: str
