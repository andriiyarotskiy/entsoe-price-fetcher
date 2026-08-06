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


class UnknownMarketError(ValueError):
    pass


def require_market(country_code: str) -> Market:
    """The single lookup point for MARKETS membership.

    Every layer that needs to know whether a country_code is a registered
    market (domain validation, timezone reconstruction, ...) should go
    through this instead of querying MARKETS directly, so an unregistered
    code always fails the same domain-meaningful way.
    """
    market = MARKETS.get(country_code)
    if market is None:
        raise UnknownMarketError(f"Unknown market: {country_code!r}")
    return market


def to_local(instant: datetime, country_code: str) -> datetime:
    """Reconstruct a market's local wall-clock time from a stored UTC instant.

    Postgres TIMESTAMPTZ only ever stores/returns a UTC instant - it does not
    remember which timezone a row originated from. This is the one explicit,
    tested place that reconstruction happens, so it never silently defaults
    to "everything is UTC".
    """
    return instant.astimezone(require_market(country_code).timezone)
