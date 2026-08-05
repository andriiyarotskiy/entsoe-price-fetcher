import logging
from datetime import datetime, timedelta
from decimal import Decimal
from xml.etree import ElementTree as ET

from src.adapters.entsoe.constants import parse_resolution
from src.domain.entities import DayAheadPrice

logger = logging.getLogger(__name__)

# The only contract type we want: "Daily" (day-ahead). ENTSO-E's A44 price
# document can also carry intraday auction results (A07) for the same
# domain/day - confirmed empirically for Spain. We ask the API to filter
# server-side (contract_MarketAgreement.Type=A01), this is a defensive
# second check so a stray non-day-ahead series is never silently stored.
_DAY_AHEAD_CONTRACT_TYPE = "A01"

# ENTSO-E EDI Library: "Introduction of different time series possibilities
# (CurveType)" - A03 ("Variable sized block") omits Point elements whose
# price is unchanged from the previous position. Forward-filling those gaps
# is only spec-correct for this curve type.
_VARIABLE_SIZED_BLOCK_CURVE_TYPE = "A03"


def _require_text(element: ET.Element, path: str, ns: dict[str, str]) -> str:
    value = element.findtext(path, namespaces=ns)
    if value is None:
        raise ValueError(f"ENTSO-E document missing required element: {path!r}")
    return value


def _parse_root(xml_text: str) -> ET.Element | None:
    """Parse the document root, or None for ENTSO-E's "no data" shape.

    ENTSO-E returns an Acknowledgement_MarketDocument (different root
    element and namespace) instead of Publication_MarketDocument when a
    query matches nothing.
    """
    root = ET.fromstring(xml_text)
    local_name = root.tag.split("}")[-1]
    if local_name == "Acknowledgement_MarketDocument":
        return None
    if local_name != "Publication_MarketDocument":
        raise ValueError(f"Unexpected ENTSO-E document root element: {local_name!r}")
    return root


def _extract_namespace(root: ET.Element) -> dict[str, str]:
    namespace_uri = root.tag.split("}")[0].strip("{")
    return {"ns": namespace_uri}


def _is_day_ahead_series(time_series: ET.Element, ns: dict[str, str], country_code: str) -> bool:
    contract_type = time_series.findtext("ns:contract_MarketAgreement.type", namespaces=ns)
    if contract_type is not None and contract_type != _DAY_AHEAD_CONTRACT_TYPE:
        logger.warning(
            "Skipping non-day-ahead TimeSeries for %s: contract_MarketAgreement.type=%s",
            country_code,
            contract_type,
        )
        return False
    return True


def _parse_points(period: ET.Element, ns: dict[str, str]) -> dict[int, Decimal]:
    """Read the Point elements physically present in the XML: position -> price."""
    points: dict[int, Decimal] = {}
    for point in period.findall("ns:Point", ns):
        position = int(_require_text(point, "ns:position", ns))
        points[position] = Decimal(_require_text(point, "ns:price.amount", ns))
    return points


def _count_positions(period_start: datetime, period_end: datetime, step: timedelta) -> int:
    """Number of resolution steps in the period, e.g. 96 for a normal PT15M day.

    Computed from the actual interval rather than hardcoded, since DST
    transition days are 92 (spring) or 100 (autumn) positions, not 96.
    """
    duration = period_end - period_start
    if duration.total_seconds() % step.total_seconds() != 0:
        raise ValueError(
            f"ENTSO-E Period duration {duration} is not an integer multiple of "
            f"resolution step {step}"
        )
    return int(duration.total_seconds() // step.total_seconds())


def _forward_fill_gaps(
    points_by_position: dict[int, Decimal], total_positions: int
) -> dict[int, Decimal]:
    """Fill in Points omitted because their price repeats the previous position's.

    Only valid for curveType=A03 - see module docstring comment above.
    Raises if position 1 is missing, since there is no prior price to carry
    forward and that indicates a corrupted document.
    """
    filled: dict[int, Decimal] = {}
    last_price: Decimal | None = None
    for position in range(1, total_positions + 1):
        if position in points_by_position:
            last_price = points_by_position[position]
        elif last_price is None:
            raise ValueError(
                "ENTSO-E Period is missing its first Point (position=1); "
                "cannot forward-fill a curveType=A03 series"
            )
        filled[position] = last_price
    return filled


def _parse_time_series(
    time_series: ET.Element, ns: dict[str, str], country_code: str
) -> list[DayAheadPrice]:
    currency = _require_text(time_series, "ns:currency_Unit.name", ns)
    period = time_series.find("ns:Period", ns)
    if period is None:
        raise ValueError("ENTSO-E TimeSeries element missing required Period child")

    resolution = _require_text(period, "ns:resolution", ns)
    step = parse_resolution(resolution)
    period_start = datetime.fromisoformat(_require_text(period, "ns:timeInterval/ns:start", ns))
    period_end = datetime.fromisoformat(_require_text(period, "ns:timeInterval/ns:end", ns))

    points_by_position = _parse_points(period, ns)

    curve_type = time_series.findtext("ns:curveType", namespaces=ns)
    if curve_type == _VARIABLE_SIZED_BLOCK_CURVE_TYPE:
        total_positions = _count_positions(period_start, period_end, step)
        points_by_position = _forward_fill_gaps(points_by_position, total_positions)
    else:
        # Forward-fill is only spec-correct for A03; for any other curve
        # type we don't know the fill semantics, so surface just what the
        # document actually contains and flag it loudly.
        logger.warning(
            "TimeSeries for %s has curveType=%s, not %s; skipping forward-fill and "
            "using only physically present Points",
            country_code,
            curve_type,
            _VARIABLE_SIZED_BLOCK_CURVE_TYPE,
        )

    return [
        DayAheadPrice(
            country_code=country_code,
            timestamp=period_start + (position - 1) * step,
            price=price,
            currency=currency,
            resolution=resolution,
        )
        for position, price in sorted(points_by_position.items())
    ]


def parse_day_ahead_prices(xml_text: str, country_code: str) -> list[DayAheadPrice]:
    """Parse an ENTSO-E day-ahead price XML response into domain objects.

    Handles multiple <TimeSeries> per document (one is common per calendar
    day) and ENTSO-E's "no data for this query" Acknowledgement_MarketDocument
    shape, which is returned instead of Publication_MarketDocument.
    """
    root = _parse_root(xml_text)
    if root is None:
        return []

    ns = _extract_namespace(root)
    prices: list[DayAheadPrice] = []
    for time_series in root.findall("ns:TimeSeries", ns):
        if not _is_day_ahead_series(time_series, ns, country_code):
            continue
        prices.extend(_parse_time_series(time_series, ns, country_code))

    return prices
