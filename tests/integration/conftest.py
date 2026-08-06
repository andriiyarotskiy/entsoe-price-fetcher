from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.adapters.db.base import Base
from src.adapters.db.models import DayAheadPriceModel

# A separate database from dev/prod, so integration tests never touch real
# data. Schema is created straight from the models rather than via `alembic
# upgrade head` for test speed; migration correctness is verified separately.
TEST_DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/entsoe_test"


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession]:
    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        await session.execute(delete(DayAheadPriceModel))
        await session.commit()
        yield session

    await engine.dispose()
