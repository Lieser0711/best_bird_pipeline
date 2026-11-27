"""Reusable date range utilities."""

from calendar import monthrange
from collections.abc import Iterator
from datetime import date, timedelta


def iter_dates(
    start_date: date,
    end_date: date,
) -> Iterator[date]:
    """Yield each date within an inclusive date range."""

    if start_date > end_date:
        raise ValueError("Invalid date range.")

    current_date = start_date

    while current_date <= end_date:
        yield current_date
        current_date += timedelta(days=1)


def iter_month_ranges(
    start_date: date,
    end_date: date,
) -> Iterator[tuple[date, date]]:
    """Split an inclusive date range into monthly intervals."""

    if start_date > end_date:
        raise ValueError("Invalid date range.")

    current_date = start_date

    while current_date <= end_date:
        last_day = monthrange(
            current_date.year,
            current_date.month,
        )[1]

        month_end = date(
            current_date.year,
            current_date.month,
            last_day,
        )

        range_end = min(month_end, end_date)

        yield current_date, range_end

        if range_end == end_date:
            break

        current_date = range_end + timedelta(days=1)


def group_consecutive_dates(
    dates: list[date],
) -> list[tuple[date, date]]:
    """Group consecutive dates into inclusive date ranges."""

    sorted_dates = sorted(set(dates))

    if not sorted_dates:
        return []

    ranges = []

    start = sorted_dates[0]
    previous = sorted_dates[0]

    for current in sorted_dates[1:]:
        if current != previous + timedelta(days=1):
            ranges.append((start, previous))
            start = current

        previous = current

    ranges.append((start, previous))

    return ranges
