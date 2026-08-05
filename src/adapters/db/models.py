from datetime import datetime
from decimal import Decimal

from sqlalchemy import TIMESTAMP, Numeric, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class DayAheadPriceModel(Base):
    __tablename__ = "day_ahead_prices"

    country_code: Mapped[str] = mapped_column(String(2), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), primary_key=True)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    resolution: Mapped[str] = mapped_column(String(10), nullable=False)
