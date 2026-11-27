"""Plan observation periods for GBIF availability monitoring."""

from __future__ import annotations

from datetime import date, timedelta

from best_bird_pipeline.utils.dates import (
    iter_dates,
    iter_month_ranges,
)


def build_daily_periods(
    snapshot_date: date,
    lookback_days: int = 30,
) -> list[tuple[date, date]]:
    """Build daily periods preceding the snapshot date."""

    if lookback_days < 1:
        raise ValueError("Lookback days must be positive.")

    end_date = snapshot_date - timedelta(days=1)
    start_date = snapshot_date - timedelta(
        days=lookback_days
    )

    return [
        (day, day)
        for day in iter_dates(start_date, end_date)
    ]


def build_monthly_periods(
    snapshot_date: date,
    history_start: date,
) -> list[tuple[date, date]]:
    """Build complete calendar months before the snapshot."""

    if history_start.day != 1:
        raise ValueError(
            "History start must be the first day of a month."
        )

    current_month_start = snapshot_date.replace(day=1)

    end_date = current_month_start - timedelta(days=1)

    if history_start > end_date:
        return []

    return list(
        iter_month_ranges(history_start, end_date)
    )

