from datetime import UTC, datetime
from decimal import Decimal

from src.adapters.db.repository import PriceRepository
from src.domain.entities import DayAheadPrice


def _price(country_code: str, hour: int, price: str = "50.00") -> DayAheadPrice:
    return DayAheadPrice(
        country_code=country_code,
        timestamp=datetime(2026, 6, 1, hour, tzinfo=UTC),
        price=Decimal(price),
        currency="EUR",
        resolution="PT60M",
    )


async def test_upsert_then_get(db_session):
    repo = PriceRepository(db_session)
    await repo.upsert_many([_price("BE", 0), _price("BE", 1)])

    stored = await repo.get_prices(country_code="BE")
    assert len(stored) == 2
    assert stored[0].price == Decimal("50.00")


async def test_upsert_is_idempotent(db_session):
    repo = PriceRepository(db_session)
    await repo.upsert_many([_price("BE", 0)])
    await repo.upsert_many([_price("BE", 0)])

    stored = await repo.get_prices(country_code="BE")
    assert len(stored) == 1


async def test_upsert_updates_the_price_on_conflict(db_session):
    repo = PriceRepository(db_session)
    await repo.upsert_many([_price("BE", 0, price="50.00")])
    await repo.upsert_many([_price("BE", 0, price="99.99")])

    stored = await repo.get_prices(country_code="BE")
    assert len(stored) == 1
    assert stored[0].price == Decimal("99.99")


async def test_upsert_dedupes_duplicate_keys_within_one_batch(db_session):
    repo = PriceRepository(db_session)
    await repo.upsert_many([_price("BE", 0, price="1.00"), _price("BE", 0, price="2.00")])

    stored = await repo.get_prices(country_code="BE")
    assert len(stored) == 1
    assert stored[0].price == Decimal("2.00")  # last one in the batch wins


async def test_get_prices_filters_by_country_and_range(db_session):
    repo = PriceRepository(db_session)
    await repo.upsert_many([_price("BE", 0), _price("BE", 12), _price("ES", 0)])

    be_only = await repo.get_prices(country_code="BE")
    assert {p.country_code for p in be_only} == {"BE"}
    assert len(be_only) == 2

    morning_only = await repo.get_prices(
        country_code="BE",
        start=datetime(2026, 6, 1, 0, tzinfo=UTC),
        end=datetime(2026, 6, 1, 6, tzinfo=UTC),
    )
    assert len(morning_only) == 1
