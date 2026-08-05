from datetime import UTC, date, datetime

from src.application.fetch_day_ahead_prices import compute_previous_month_range
from src.domain.markets import MARKETS


def test_be_and_es_share_the_same_utc_window_in_june():
    be_start, be_end = compute_previous_month_range(MARKETS["BE"], reference_date=date(2026, 7, 1))
    es_start, es_end = compute_previous_month_range(MARKETS["ES"], reference_date=date(2026, 7, 1))
    assert (be_start, be_end) == (es_start, es_end)
    assert be_start == datetime(2026, 5, 31, 22, tzinfo=UTC)
    assert be_end == datetime(2026, 6, 30, 22, tzinfo=UTC)


def test_pt_window_is_one_hour_behind_es_be_in_june():
    # Portugal is on WET/WEST (UTC+1 in June), Spain/Belgium on CET/CEST
    # (UTC+2 in June) - same local calendar month, different UTC window.
    pt_start, pt_end = compute_previous_month_range(MARKETS["PT"], reference_date=date(2026, 7, 1))
    assert pt_start == datetime(2026, 5, 31, 23, tzinfo=UTC)
    assert pt_end == datetime(2026, 6, 30, 23, tzinfo=UTC)


def test_year_rollover():
    start, end = compute_previous_month_range(MARKETS["BE"], reference_date=date(2026, 1, 1))
    assert start == datetime(2025, 11, 30, 23, tzinfo=UTC)  # 2025-12-01 00:00 CET
    assert end == datetime(2025, 12, 31, 23, tzinfo=UTC)  # 2026-01-01 00:00 CET


def test_range_reflects_a_dst_transition_within_the_month():
    # Previous month = March 2026, which itself contains the spring-forward
    # transition (2026-03-29): start is measured in CET (+1), end in CEST
    # (+2) - the window is 1 hour shorter than a plain 31-day span.
    start, end = compute_previous_month_range(MARKETS["BE"], reference_date=date(2026, 4, 1))
    assert start == datetime(2026, 2, 28, 23, tzinfo=UTC)  # 2026-03-01 00:00 CET
    assert end == datetime(2026, 3, 31, 22, tzinfo=UTC)  # 2026-04-01 00:00 CEST
    assert (end - start).total_seconds() == 31 * 24 * 3600 - 3600
