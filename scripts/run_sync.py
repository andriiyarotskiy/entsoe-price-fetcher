import asyncio
import sys

import httpx

from src.adapters.db.repository import PriceRepository
from src.adapters.db.session import async_session_factory
from src.adapters.entsoe.client import EntsoEClient
from src.application.fetch_day_ahead_prices import FetchDayAheadPricesUseCase
from src.config import configure_logging

configure_logging()


async def main() -> int:
    async with httpx.AsyncClient(timeout=30.0) as http_client:
        client = EntsoEClient(http_client=http_client)
        async with async_session_factory() as session:
            use_case = FetchDayAheadPricesUseCase(client, PriceRepository(session))
            results = await use_case.execute()

    failed = False
    for country_code, result in results.items():
        print(f"{country_code}: {result.status} - {result.detail}")
        if result.status == "failed":
            failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    # start = time.time()
    sys.exit(asyncio.run(main()))
    # print(f"Done in {time.time() - start:.2f}s")
