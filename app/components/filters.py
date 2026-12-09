"""Reusable filter components for the Streamlit application."""

import calendar
from datetime import date

import pandas as pd
import streamlit as st
from components.metric_config import HOTSPOT_METRICS

MONTHS = {month: calendar.month_name[month] for month in range(1, 13)}


def select_species(
    species: pd.DataFrame,
    key: str = "species_selector",
) -> int:
    """Render a bird species selector."""

    species_names = dict(
        zip(
            species["species_key"],
            species["common_name_de"],
        )
    )

    selected = st.selectbox(
        "Bird species",
        options=list(species_names),
        format_func=lambda value: species_names[value],
        key=key,
    )

    return int(selected)


def select_month(
    default_month: int = 6,
    key: str = "month_selector",
) -> int:
    """Render a calendar month selector."""

    return st.selectbox(
        "Month",
        options=list(MONTHS),
        index=default_month - 1,
        format_func=lambda value: MONTHS[value],
        key=key,
    )


def select_calendar_week() -> int:
    """Select a date and derive its ISO calendar week."""

    selected_date = st.date_input(
        "When would you like to go birdwatching?",
        value=date.today(),
        format="DD.MM.YYYY",
        key="explore_region_date",
        help=(
            "Select a date to explore historical bird "
            "observations for the corresponding calendar week."
        ),
    )

    iso_year, iso_week, _ = selected_date.isocalendar()

    week_start = date.fromisocalendar(iso_year, iso_week, 1)

    week_end = date.fromisocalendar(iso_year, iso_week, 7)

    st.caption(f"Calendar week {iso_week} · {week_start:%d %b} – {week_end:%d %b}")

    return iso_week


def get_calendar_week_label(iso_week: int) -> str:
    """Return an approximate seasonal label for an ISO week."""

    # Use an ISO year containing 53 weeks.
    reference_year = 2020

    week_start = date.fromisocalendar(
        reference_year,
        iso_week,
        1,
    )

    week_end = date.fromisocalendar(
        reference_year,
        iso_week,
        7,
    )

    return f"Week {iso_week} · {week_start:%d %b} – {week_end:%d %b}"


def select_hotspot_metric() -> str:
    """Select the metric displayed on the hotspot map."""

    return st.selectbox(
        "Map metric",
        options=list(HOTSPOT_METRICS),
        format_func=lambda metric: HOTSPOT_METRICS[metric]["label"],
        key="hotspot_metric",
    )


def select_hotspot_min_active_days(
    max_active_days: int,
    default: int = 10,
) -> int:
    """Select the minimum observation activity per grid."""

    return st.number_input(
        "Minimum active days",
        min_value=1,
        max_value=max(1, max_active_days),
        value=min(default, max(1, max_active_days)),
        step=1,
        key="hotspot_min_active_days",
        help=(
            "Minimum number of days with observation reports "
            "required for a grid to be included in the "
            "hotspot analysis."
        ),
    )


def select_hotspot(
    ranking: pd.DataFrame,
) -> str | None:
    """Select a hotspot from the ranked grid cells."""

    if ranking.empty:
        return None

    labels = {}

    for _, hotspot in ranking.iterrows():
        district = (
            str(hotspot["district_name"])
            if pd.notna(hotspot["district_name"])
            else "Unassigned area"
        )

        municipality = (
            str(hotspot["municipality_name"])
            if pd.notna(hotspot["municipality_name"])
            else "Unknown municipality"
        )

        state = (
            str(hotspot["state_name"])
            if pd.notna(hotspot["state_name"])
            else "Unknown state"
        )

        grid_id = hotspot["grid_id"]

        labels[grid_id] = (
            f"#{int(hotspot['rank'])} · "
            f"{district} · {municipality} · "
            f"{state} ({grid_id})"
        )

    return st.selectbox(
        "Select a hotspot",
        options=ranking["grid_id"].tolist(),
        format_func=lambda grid_id: labels[grid_id],
        key="selected_hotspot_grid",
        help=(
            "Select a ranked grid cell to explore its "
            "species composition and seasonal diversity."
        ),
    )
