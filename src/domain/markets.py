from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Market:
    """A tracked electricity market: its own civil timezone and currency.

    This is the single place a new market is registered - nothing else in
    the domain or application layer needs to change to support one.
    """

    country_code: str
    timezone: ZoneInfo
    currency: str


MARKETS: dict[str, Market] = {
    "ES": Market("ES", ZoneInfo("Europe/Madrid"), "EUR"),
    "PT": Market("PT", ZoneInfo("Europe/Lisbon"), "EUR"),
    "BE": Market("BE", ZoneInfo("Europe/Brussels"), "EUR"),
}


def to_local(instant: datetime, country_code: str) -> datetime:
    """Reconstruct a market's local wall-clock time from a stored UTC instant.

    Postgres TIMESTAMPTZ only ever stores/returns a UTC instant - it does not
    remember which timezone a row originated from. This is the one explicit,
    tested place that reconstruction happens, so it never silently defaults
    to "everything is UTC".
    """
    return instant.astimezone(MARKETS[country_code].timezone)
