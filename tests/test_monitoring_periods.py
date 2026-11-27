"""Unit tests for monitoring period planning."""

from datetime import date

import pytest

from best_bird_pipeline.utils.monitoring_periods import (
    build_daily_periods,
    build_monthly_periods,
)


def test_build_daily_periods():
    periods = build_daily_periods(
        snapshot_date=date(2026, 11, 27),
        lookback_days=30,
    )

    assert len(periods) == 30

    assert periods[0] == (
        date(2026, 10, 28),
        date(2026, 10, 28),
    )

    assert periods[-1] == (
        date(2026, 11, 26),
        date(2026, 11, 26),
    )

    assert all(
        start == end
        for start, end in periods
    )


def test_single_daily_period():
    periods = build_daily_periods(
        snapshot_date=date(2026, 11, 27),
        lookback_days=1,
    )

    assert periods == [
        (date(2026, 11, 26), date(2026, 11, 26))
    ]


@pytest.mark.parametrize("lookback_days", [0, -1])
def test_invalid_lookback_days(lookback_days):
    with pytest.raises(
        ValueError,
        match="Lookback days must be positive",
    ):
        build_daily_periods(
            snapshot_date=date(2026, 11, 27),
            lookback_days=lookback_days,
        )


def test_daily_periods_cross_year():
    periods = build_daily_periods(
        snapshot_date=date(2026, 1, 2),
        lookback_days=3,
    )

    assert periods == [
        (date(2025, 12, 30), date(2025, 12, 30)),
        (date(2025, 12, 31), date(2025, 12, 31)),
        (date(2026, 1, 1), date(2026, 1, 1)),
    ]


def test_build_monthly_periods():
    periods = build_monthly_periods(
        snapshot_date=date(2026, 11, 27),
        history_start=date(2025, 1, 1),
    )

    assert len(periods) == 22

    assert periods[0] == (
        date(2025, 1, 1),
        date(2025, 1, 31),
    )

    assert periods[-1] == (
        date(2026, 10, 1),
        date(2026, 10, 31),
    )


def test_monthly_periods_leap_year():
    periods = build_monthly_periods(
        snapshot_date=date(2024, 3, 1),
        history_start=date(2024, 2, 1),
    )

    assert periods == [
        (date(2024, 2, 1), date(2024, 2, 29))
    ]


def test_monthly_periods_non_leap_year():
    periods = build_monthly_periods(
        snapshot_date=date(2025, 3, 1),
        history_start=date(2025, 2, 1),
    )

    assert periods == [
        (date(2025, 2, 1), date(2025, 2, 28))
    ]


def test_monthly_periods_cross_year():
    periods = build_monthly_periods(
        snapshot_date=date(2026, 1, 1),
        history_start=date(2025, 12, 1),
    )

    assert periods == [
        (date(2025, 12, 1), date(2025, 12, 31))
    ]


def test_no_complete_months():
    periods = build_monthly_periods(
        snapshot_date=date(2026, 11, 27),
        history_start=date(2026, 11, 1),
    )

    assert periods == []


def test_invalid_history_start():
    with pytest.raises(
        ValueError,
        match="History start must be the first day",
    ):
        build_monthly_periods(
            snapshot_date=date(2026, 11, 27),
            history_start=date(2025, 1, 15),
        )


