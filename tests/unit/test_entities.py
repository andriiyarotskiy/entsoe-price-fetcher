from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.domain.entities import DayAheadPrice


def _price(**overrides):
    fields = {
        "country_code": "ES",
        "timestamp": datetime(2026, 6, 1, tzinfo=UTC),
        "price": Decimal("10"),
        "currency": "EUR",
        "resolution": "PT15M",
    }
    fields.update(overrides)
    return DayAheadPrice(**fields)


def test_negative_price_is_valid():
    # EU day-ahead prices legitimately go negative (high renewable output) -
    # this must not be rejected.
    price = _price(price=Decimal("-12.34"))
    assert price.price == Decimal("-12.34")


def test_non_eur_currency_is_rejected():
    with pytest.raises(ValidationError):
        _price(currency="USD")


def test_naive_timestamp_is_rejected():
    with pytest.raises(ValidationError):
        _price(timestamp=datetime(2026, 6, 1))


def test_unknown_country_code_is_rejected():
    with pytest.raises(ValidationError):
        _price(country_code="FR")
