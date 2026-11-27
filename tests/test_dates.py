"""Tests for date range utilities."""

from datetime import date

import pytest

from best_bird_pipeline.utils.dates import (
    group_consecutive_dates,
    iter_dates,
    iter_month_ranges,
)


def test_iter_dates():
    result = list(
        iter_dates(
            date(2025, 1, 1),
            date(2025, 1, 3),
        )
    )

    assert result == [
        date(2025, 1, 1),
        date(2025, 1, 2),
        date(2025, 1, 3),
    ]


def test_iter_month_ranges():
    result = list(
        iter_month_ranges(
            date(2025, 1, 15),
            date(2025, 3, 10),
        )
    )

    assert result == [
        (date(2025, 1, 15), date(2025, 1, 31)),
        (date(2025, 2, 1), date(2025, 2, 28)),
        (date(2025, 3, 1), date(2025, 3, 10)),
    ]


def test_leap_year():
    result = list(
        iter_month_ranges(
            date(2024, 2, 1),
            date(2024, 2, 29),
        )
    )

    assert result == [(date(2024, 2, 1), date(2024, 2, 29))]


def test_single_day():
    day = date(2025, 1, 1)

    assert list(iter_dates(day, day)) == [day]
    assert list(iter_month_ranges(day, day)) == [(day, day)]


@pytest.mark.parametrize(
    "function",
    [iter_dates, iter_month_ranges],
)
def test_invalid_date_range(function):
    with pytest.raises(ValueError):
        list(
            function(
                date(2025, 2, 1),
                date(2025, 1, 1),
            )
        )


def test_group_consecutive_dates():

    dates = [
        date(2025, 6, 1),
        date(2025, 6, 2),
        date(2025, 6, 5),
    ]

    assert group_consecutive_dates(dates) == [
        (date(2025, 6, 1), date(2025, 6, 2)),
        (date(2025, 6, 5), date(2025, 6, 5)),
    ]


def test_group_empty_dates():

    assert group_consecutive_dates([]) == []


def test_group_unsorted_duplicate_dates():

    dates = [
        date(2025, 6, 2),
        date(2025, 6, 1),
        date(2025, 6, 2),
    ]

    assert group_consecutive_dates(dates) == [
        (date(2025, 6, 1), date(2025, 6, 2)),
    ]
