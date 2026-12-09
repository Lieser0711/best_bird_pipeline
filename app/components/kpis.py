"""Reusable KPI components for the Streamlit application."""

import pandas as pd
import streamlit as st


def render_find_bird_kpis(metrics: pd.DataFrame) -> None:
    """Render summary metrics for a selected species and month."""

    observation_count = int(metrics["observation_count"].sum())

    grids_with_detections = metrics.loc[
        metrics["observation_count"] > 0,
        "grid_id",
    ].nunique()

    individual_count_sum = metrics["individual_count_sum"].sum()

    individual_count_valid_n = metrics["individual_count_valid_n"].sum()

    mean_individual_count = (
        individual_count_sum / individual_count_valid_n
        if individual_count_valid_n > 0
        else None
    )

    individual_count_coverage = (
        individual_count_valid_n / observation_count if observation_count > 0 else None
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        label="Reported observations",
        value=(f"{observation_count:,}" if not metrics.empty else "—"),
        help=(
            "Total number of observation records for the selected species and month."
        ),
    )

    col2.metric(
        label="Grids with detections",
        value=(f"{grids_with_detections:,}" if not metrics.empty else "—"),
        help=(
            "Number of grid cells with at least one "
            "reported observation of the selected species."
        ),
    )

    col3.metric(
        label="Mean individual count",
        value=(
            f"{mean_individual_count:.1f}" if mean_individual_count is not None else "—"
        ),
        help=(
            "Average number of individuals per observation "
            "record with a valid individual count."
        ),
    )

    col4.metric(
        label="Individual count coverage",
        value=(
            f"{individual_count_coverage:.1%}"
            if individual_count_coverage is not None
            else "—"
        ),
        help=("Proportion of observation records containing a valid individual count."),
    )


def render_regional_coverage_kpis(
    coverage: pd.DataFrame,
) -> None:
    """Render a compact regional observation coverage overview."""

    if coverage.empty:
        st.info("No regional coverage information available.")
        return

    row = coverage.iloc[0]

    selected_grids = int(row["selected_grid_count"])
    historical_weeks = int(row["historical_weeks"])
    calendar_days = int(row["possible_calendar_days"])
    possible_grid_days = int(row["possible_grid_days"])
    active_grid_days = int(row["active_grid_days"])

    coverage_share = row["spatiotemporal_coverage"]

    st.subheader("Observation coverage")

    columns = st.columns(6)

    columns[0].metric(
        "Selected grids",
        f"{selected_grids:,}",
    )

    columns[1].metric(
        "Historical weeks",
        historical_weeks,
    )

    columns[2].metric(
        "Calendar days",
        calendar_days,
    )

    columns[3].metric(
        "Possible grid-days",
        f"{possible_grid_days:,}",
        help="Selected grids multiplied by calendar days.",
    )

    columns[4].metric(
        "Active grid-days",
        f"{active_grid_days:,}",
        help=("Grid-day combinations with at least one observation report."),
    )

    columns[5].metric(
        "Data coverage",
        (f"{coverage_share:.1%}" if pd.notna(coverage_share) else "N/A"),
        help=(
            "Spatiotemporal coverage: percentage of possible "
            "grid-days with at least one observation report "
            "of any of the 12 selected bird species."
        ),
    )

    if pd.notna(coverage_share):
        st.progress(float(coverage_share))

        st.caption(
            f"Observation reports are available for "
            f"{active_grid_days:,} of "
            f"{possible_grid_days:,} possible grid-days."
        )


def render_hotspot_coverage_kpis(
    coverage: pd.DataFrame,
) -> None:
    """Render nationwide spatiotemporal observation coverage."""

    if coverage.empty:
        st.info("No coverage information available.")
        return

    row = coverage.iloc[0]

    total_grids = int(row["total_grids"])
    historical_months = int(row["historical_months"])
    calendar_days = int(row["possible_calendar_days"])
    possible_grid_days = int(row["possible_grid_days"])
    active_grid_days = int(row["active_grid_days"])

    coverage_share = row["spatiotemporal_coverage"]

    st.subheader("Observation coverage")

    columns = st.columns(6)

    columns[0].metric(
        "Total grids",
        f"{total_grids:,}",
    )

    columns[1].metric(
        "Historical months",
        historical_months,
    )

    columns[2].metric(
        "Calendar days",
        calendar_days,
    )

    columns[3].metric(
        "Possible grid-days",
        f"{possible_grid_days:,}",
        help="Total grids multiplied by possible calendar days.",
    )

    columns[4].metric(
        "Active grid-days",
        f"{active_grid_days:,}",
        help=("Distinct grid-day combinations with at least one observation report."),
    )

    columns[5].metric(
        "Data coverage",
        (f"{coverage_share:.1%}" if pd.notna(coverage_share) else "N/A"),
        help=(
            "Percentage of possible grid-days with at least "
            "one observation report of any selected bird species."
        ),
    )

    if pd.notna(coverage_share):
        st.progress(float(coverage_share))

        st.caption(
            f"Observation reports are available for "
            f"{active_grid_days:,} of "
            f"{possible_grid_days:,} possible grid-days."
        )


def render_hotspot_analysis_kpis(
    metrics: pd.DataFrame,
    eligible_metrics: pd.DataFrame,
    min_active_days: int,
) -> None:
    """Render observation activity and hotspot eligibility metrics."""

    active_grids = len(metrics)
    eligible_grids = len(eligible_metrics)

    eligible_share = eligible_grids / active_grids if active_grids > 0 else None

    total_observations = int(metrics["total_observations"].sum())

    st.subheader("Hotspot analysis")

    columns = st.columns(4)

    columns[0].metric(
        "Active grids",
        f"{active_grids:,}",
        help="Grids with at least one observation report.",
    )

    columns[1].metric(
        "Eligible grids",
        f"{eligible_grids:,}",
        help=("Grids meeting the selected minimum number of active observation days."),
    )

    columns[2].metric(
        "Eligible grid share",
        (f"{eligible_share:.1%}" if eligible_share is not None else "N/A"),
        help="Percentage of active grids meeting the threshold.",
    )

    columns[3].metric(
        "Observation reports",
        f"{total_observations:,}",
        help=(
            "Total observation reports across all active "
            "grids, before applying the activity filter."
        ),
    )

    st.caption(
        f"Hotspot analysis includes grids with at least "
        f"{min_active_days} active observation days."
    )


def render_selected_hotspot_kpis(
    hotspot: pd.Series,
) -> None:
    """Render diversity and activity metrics for a selected hotspot."""

    columns = st.columns(4)

    columns[0].metric(
        "Average daily richness",
        f"{hotspot['avg_daily_species_richness']:.2f}",
        help=(
            "Average number of distinct species reported per active observation day."
        ),
    )

    columns[1].metric(
        "Total species",
        int(hotspot["unique_species"]),
        help="Distinct selected species reported in this grid.",
    )

    evenness = hotspot["species_evenness"]

    columns[2].metric(
        "Species evenness",
        f"{evenness:.2f}" if pd.notna(evenness) else "N/A",
        help=(
            "Evenness of observation reports across species. "
            "Undefined for single-species grids."
        ),
    )

    columns[3].metric(
        "Active observation days",
        int(hotspot["active_observation_days"]),
    )

    st.caption(
        f"{int(hotspot['total_observations']):,} observation reports"
        f" · {int(hotspot['years_with_observations'])} of "
        f"{int(hotspot['reference_years'])} historical years "
        f"with observations."
    )
