from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, field_validator, model_validator

from src.domain.markets import MARKETS


class DayAheadPrice(BaseModel):
    """A single day-ahead price point for one market and one time slot."""

    country_code: str
    timestamp: datetime
    price: Decimal
    currency: str
    resolution: str

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_tz_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        return value

    @model_validator(mode="after")
    def country_and_currency_must_match_a_registered_market(self) -> "DayAheadPrice":
        market = MARKETS.get(self.country_code)
        if market is None:
            raise ValueError(f"Unknown market: {self.country_code!r}")
        if self.currency != market.currency:
            raise ValueError(
                f"Unexpected currency {self.currency!r} for {self.country_code}, "
                f"expected {market.currency!r}"
            )
        return self
