import re
from datetime import timedelta

# ENTSO-E EIC codes for the bidding zones we fetch. Confirmed empirically
# against the live API (see tests/fixtures/ for captured sample responses).
# Keyed the same as src.domain.markets.MARKETS - every registered market
# needs an entry here too (EntsoEClient raises a clear error if one is
# missing; tests/unit/test_constants.py asserts the two stay in sync).
EIC_CODES: dict[str, str] = {
    "ES": "10YES-REE------0",
    "PT": "10YPT-REN------W",
    "BE": "10YBE----------2",
}


_RESOLUTION_PATTERN = re.compile(r"^PT(\d+)([MH])$")


def parse_resolution(resolution: str) -> timedelta:
    """Convert an ENTSO-E resolution string (e.g. "PT15M", "PT60M") to a timedelta."""
    match = _RESOLUTION_PATTERN.match(resolution)
    if not match:
        raise ValueError(f"Unsupported ENTSO-E resolution format: {resolution!r}")
    amount, unit = int(match.group(1)), match.group(2)
    return timedelta(minutes=amount) if unit == "M" else timedelta(hours=amount)
