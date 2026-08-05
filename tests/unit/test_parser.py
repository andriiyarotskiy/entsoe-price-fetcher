from collections import defaultdict
from pathlib import Path

import pytest

from src.adapters.entsoe.parser import parse_day_ahead_prices
from src.domain.markets import to_local

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text()


def _build_document(
    *,
    curve_type: str,
    resolution: str,
    start: str,
    end: str,
    points: dict[int, float],
) -> str:
    points_xml = "\n".join(
        f"""      <Point>
        <position>{position}</position>
        <price.amount>{price}</price.amount>
      </Point>"""
        for position, price in points.items()
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Publication_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-3:publicationdocument:7:3">
  <mRID>1</mRID>
  <TimeSeries>
    <mRID>1</mRID>
    <contract_MarketAgreement.type>A01</contract_MarketAgreement.type>
    <currency_Unit.name>EUR</currency_Unit.name>
    <curveType>{curve_type}</curveType>
    <Period>
      <timeInterval>
        <start>{start}</start>
        <end>{end}</end>
      </timeInterval>
      <resolution>{resolution}</resolution>
{points_xml}
    </Period>
  </TimeSeries>
</Publication_MarketDocument>"""


def _points_by_local_date(prices):
    # Group by each market's own calendar date, not the raw UTC date - a
    # local day straddles two UTC dates near midnight, which would otherwise
    # split a single DST-transition day's points across two false buckets.
    by_date = defaultdict(list)
    for price in prices:
        local_date = to_local(price.timestamp, price.country_code).date()
        by_date[local_date].append(price)
    return by_date


def test_parses_a_normal_month():
    prices = parse_day_ahead_prices(_load("be_2026-06.xml"), "BE")
    assert len(prices) == 2880
    assert all(p.country_code == "BE" for p in prices)
    assert all(p.resolution == "PT15M" for p in prices)
    assert len({p.timestamp for p in prices}) == len(prices)  # no duplicate timestamps


def test_spring_forward_day_is_short_by_one_hour_of_points():
    # 2026-03-29 is the EU spring-forward transition: a 23-hour day, one
    # fewer hour (4 quarter-hours) of points than the day before it.
    prices = parse_day_ahead_prices(_load("be_dst_spring_2026-03.xml"), "BE")
    by_date = _points_by_local_date(prices)
    assert len(by_date) == 2
    counts = sorted(len(points) for points in by_date.values())
    assert counts == [92, 96]


def test_fall_back_day_has_one_extra_hour_of_points():
    # 2025-10-26 is the EU fall-back transition: a 25-hour day, one more
    # hour of points than a normal day. The XML itself has a curveType=A03
    # gap (a Point is missing where the price repeats) - the parser must
    # forward-fill it to recover the full 100 quarter-hour slots.
    prices = parse_day_ahead_prices(_load("be_dst_fall_2025-10.xml"), "BE")
    by_date = _points_by_local_date(prices)
    assert len(by_date) == 2
    counts = sorted(len(points) for points in by_date.values())
    assert counts == [96, 100]


def test_no_data_response_returns_empty_list():
    # ENTSO-E's shape for "nothing matches this query" - a different root
    # element and namespace entirely, not an empty Publication_MarketDocument.
    ack_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Acknowledgement_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-3:acknowledgementdocument:4:0">
  <mRID>1</mRID>
  <Reason><code>999</code><text>No matching data found</text></Reason>
</Acknowledgement_MarketDocument>"""
    assert parse_day_ahead_prices(ack_xml, "BE") == []


def test_skips_intraday_auction_series_mixed_into_the_same_document():
    # Confirmed against the live API: Spain's A44 response can bundle A07
    # (intraday auction) TimeSeries alongside the A01 (day-ahead) one for
    # the same day. Only the A01 series' points should come through - a
    # full 96-slot day (PT15M) after forward-filling curveType=A03 gaps.
    prices = parse_day_ahead_prices(_load("es_mixed_contract_types_2026-06-01.xml"), "ES")
    assert len(prices) == 96
    assert all(p.country_code == "ES" for p in prices)


def test_forward_fills_a03_gap_where_price_repeats():
    # Position 14 is omitted because its price equals position 13's - the
    # documented curveType=A03 behaviour. Point at position 96 is present so
    # the last stretch of the day isn't itself treated as a gap needing fill.
    points = {p: 50.0 for p in range(1, 14)}
    points[13] = 42.5
    # 14 deliberately omitted (same price as 13)
    points.update({p: 50.0 for p in range(15, 97)})
    xml = _build_document(
        curve_type="A03",
        resolution="PT15M",
        start="2026-06-01T00:00Z",
        end="2026-06-02T00:00Z",
        points=points,
    )
    prices = parse_day_ahead_prices(xml, "BE")
    assert len(prices) == 96
    assert prices[12].price == prices[13].price == 42.5  # positions 13, 14 (0-indexed)


def test_missing_first_point_raises_value_error():
    points = {p: 50.0 for p in range(2, 97)}  # position 1 missing
    xml = _build_document(
        curve_type="A03",
        resolution="PT15M",
        start="2026-06-01T00:00Z",
        end="2026-06-02T00:00Z",
        points=points,
    )
    with pytest.raises(ValueError, match="position=1"):
        parse_day_ahead_prices(xml, "BE")


def test_non_a03_curve_type_skips_forward_fill_and_logs_warning(caplog):
    # Only positions physically present should be returned - forward-fill is
    # only spec-correct for A03, so a different curveType must not trigger it.
    points = {1: 50.0, 5: 60.0, 96: 70.0}
    xml = _build_document(
        curve_type="A01",
        resolution="PT15M",
        start="2026-06-01T00:00Z",
        end="2026-06-02T00:00Z",
        points=points,
    )
    prices = parse_day_ahead_prices(xml, "BE")
    assert len(prices) == 3
    assert {p.price for p in prices} == {50.0, 60.0, 70.0}
    assert any("curveType=A01" in record.message for record in caplog.records)
