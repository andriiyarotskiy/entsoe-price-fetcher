import logging
from datetime import UTC, datetime

import httpx
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from src.adapters.entsoe.constants import EIC_CODES
from src.adapters.entsoe.parser import parse_day_ahead_prices
from src.config import settings
from src.domain.entities import DayAheadPrice
from src.domain.ports import EntsoEClientPort

logger = logging.getLogger(__name__)

ENTSOE_API_URL = "https://web-api.tp.entsoe.eu/api"
DAY_AHEAD_PRICES_DOCUMENT_TYPE = "A44"
DAY_AHEAD_CONTRACT_TYPE = "A01"


class EntsoEHttpError(Exception):
    """An HTTP error response from ENTSO-E.

    Built without touching httpx's own exception message or request/response
    objects: those embed the full request URL, which contains the API key
    as a query parameter. This is always safe to log.
    """

    def __init__(self, status_code: int, body: str) -> None:
        self.status_code = status_code
        super().__init__(f"ENTSO-E API returned HTTP {status_code}: {body[:500]}")


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, EntsoEHttpError):
        return exc.status_code == 429 or exc.status_code >= 500
    return False


class EntsoEClient(EntsoEClientPort):
    """Adapter for the ENTSO-E Transparency Platform day-ahead price endpoint."""

    def __init__(self, api_key: str | None = None, timeout: float = 30.0) -> None:
        self._api_key = api_key or settings.entsoe_api_key.get_secret_value()
        self._timeout = timeout

    @retry(
        retry=retry_if_exception(_is_retryable),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def _request(self, params: dict[str, str]) -> str:                
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.get(ENTSOE_API_URL, params=params)
        if response.status_code >= 400:
            raise EntsoEHttpError(response.status_code, response.text)
        return response.text

    async def fetch_day_ahead_prices(
        self,
        country_code: str,
        period_start: datetime,
        period_end: datetime,
    ) -> list[DayAheadPrice]:
        eic_code = EIC_CODES.get(country_code)
        if eic_code is None:
            raise ValueError(f"No ENTSO-E EIC code configured for market {country_code!r}")
        params = {
            "securityToken": self._api_key,
            "documentType": DAY_AHEAD_PRICES_DOCUMENT_TYPE,
            "contract_MarketAgreement.Type": DAY_AHEAD_CONTRACT_TYPE,
            "in_Domain": eic_code,
            "out_Domain": eic_code,
            "periodStart": period_start.astimezone(UTC).strftime("%Y%m%d%H%M"),
            "periodEnd": period_end.astimezone(UTC).strftime("%Y%m%d%H%M"),
        }
        xml_text = await self._request(params)
        prices = parse_day_ahead_prices(xml_text, country_code)

        # ENTSO-E may chunk/return data aligned to its own internal day
        # boundaries rather than exactly our requested window (observed for
        # Portugal). Trim explicitly so callers always get exactly what they
        # asked for, regardless of source-side chunking conventions.
        return [p for p in prices if period_start <= p.timestamp < period_end]
