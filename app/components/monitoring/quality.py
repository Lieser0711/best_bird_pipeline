"""Data quality monitoring visualizations."""

import altair as alt
import pandas as pd
import streamlit as st
from components.monitoring.overview import (
    format_count,
    format_percentage,
)
from services.monitoring.quality import (
    load_fact_quality,
    load_grid_assignment_quality,
    load_monthly_quality,
    load_provider_quality,
    load_species_quality,
)

QUALITY_METRICS = {
    "spatial_assignment_rate": "Spatial assignment rate",
    "individual_count_coverage": "Individual count coverage",
    "coordinate_uncertainty_coverage": ("Coordinate uncertainty coverage"),
}

QUALITY_COLORS = [
    "#528263",
    "#829db4",
    "#c69b58",
]


def render_fact_quality(
    summary: pd.DataFrame,
) -> None:
    """Render analytical data quality indicators."""

    st.subheader("Analytical data quality")

    if summary.empty:
        st.info("No quality data available.")
        return

    row = summary.iloc[0]

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total observations",
        format_count(row["total_observations"]),
    )

    col2.metric(
        "Spatial assignment",
        format_percentage(row["spatial_assignment_rate"]),
    )

    col3.metric(
        "Individual count coverage",
        format_percentage(row["individual_count_coverage"]),
        help=(
            "Share of observation records with a valid number of observed individuals."
        ),
    )

    col4.metric(
        "Coordinate uncertainty coverage",
        format_percentage(row["coordinate_uncertainty_coverage"]),
        help=(
            "Share of observation records with a reported "
            "coordinate uncertainty in meters. "
            "This measures completeness, not spatial accuracy."
        ),
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Duplicate records",
        format_count(row["duplicate_records"]),
    )

    col2.metric(
        "Unassigned observations",
        format_count(row["spatially_unassigned"]),
    )

    col3.metric(
        "Invalid individual counts",
        format_count(row["invalid_individual_counts"]),
    )

    uncertainty = row["median_coordinate_uncertainty"]

    col4.metric(
        "Median coordinate uncertainty",
        (f"{uncertainty:,.0f} m" if pd.notna(uncertainty) else "—"),
    )

    st.caption(
        "These indicators describe records retained "
        "in the analytical fact table after validation."
    )


def render_quality_trends(
    monthly: pd.DataFrame,
) -> None:
    """Visualize monthly data quality trends."""

    st.subheader("Monthly quality trends")

    if monthly.empty:
        st.info("No monthly quality data available.")
        return

    selected_metrics = st.multiselect(
        "Quality indicators",
        options=list(QUALITY_METRICS),
        default=list(QUALITY_METRICS),
        format_func=lambda value: QUALITY_METRICS[value],
        key="monitoring_quality_trends",
    )

    if not selected_metrics:
        st.info("Select at least one quality indicator.")
        return

    data = monthly.melt(
        id_vars=["month_start", "observation_count"],
        value_vars=selected_metrics,
        var_name="metric",
        value_name="value",
    )

    data["metric_label"] = data["metric"].map(QUALITY_METRICS)

    chart = (
        alt.Chart(data)
        .mark_line(point=True, strokeWidth=2)
        .encode(
            x=alt.X(
                "month_start:T",
                title=None,
                axis=alt.Axis(format="%b %Y"),
            ),
            y=alt.Y(
                "value:Q",
                title="Coverage",
                scale=alt.Scale(domain=[0, 1]),
                axis=alt.Axis(format="%"),
            ),
            color=alt.Color(
                "metric_label:N",
                title=None,
                scale=alt.Scale(
                    domain=list(QUALITY_METRICS.values()),
                    range=QUALITY_COLORS,
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    "month_start:T",
                    title="Month",
                    format="%B %Y",
                ),
                alt.Tooltip(
                    "metric_label:N",
                    title="Indicator",
                ),
                alt.Tooltip(
                    "value:Q",
                    title="Coverage",
                    format=".2%",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",",
                ),
            ],
        )
        .properties(height=300)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )


def render_spatial_quality(
    assignments: pd.DataFrame,
) -> None:
    """Visualize spatial assignment outcomes."""

    st.subheader("Spatial assignment quality")

    if assignments.empty:
        st.info("No spatial assignment data available.")
        return

    status_labels = {
        "matched": "Matched",
        "multiple_matches": "Multiple matches",
        "unmatched": "Unmatched",
    }

    data = assignments.copy()

    data["status_label"] = (
        data["grid_assignment_status"]
        .map(status_labels)
        .fillna(data["grid_assignment_status"])
    )

    chart = (
        alt.Chart(data)
        .mark_bar()
        .encode(
            x=alt.X(
                "observation_share:Q",
                stack="zero",
                title="Share of observations",
                axis=alt.Axis(format="%"),
                scale=alt.Scale(domain=[0, 1]),
            ),
            color=alt.Color(
                "status_label:N",
                title=None,
                scale=alt.Scale(
                    domain=list(status_labels.values()),
                    range=[
                        "#528263",
                        "#c69b58",
                        "#c87568",
                    ],
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    "status_label:N",
                    title="Assignment status",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",",
                ),
                alt.Tooltip(
                    "observation_share:Q",
                    title="Share",
                    format=".2%",
                ),
            ],
        )
        .properties(height=60)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.dataframe(
        data[
            [
                "status_label",
                "observation_count",
                "observation_share",
            ]
        ],
        hide_index=True,
        use_container_width=True,
        column_config={
            "status_label": "Assignment status",
            "observation_count": "Observations",
            "observation_share": (
                st.column_config.NumberColumn(
                    "Share",
                    format="percent",
                )
            ),
        },
    )

    st.caption(
        "Multiple matches are resolved deterministically. "
        "Unmatched records remain in the fact table but "
        "are excluded from grid-based analyses."
    )


def render_species_quality(
    species_quality: pd.DataFrame,
) -> None:
    """Compare data quality indicators across species."""

    st.subheader("Data quality by species")

    if species_quality.empty:
        st.info("No species quality data available.")
        return

    metric = st.selectbox(
        "Species quality indicator",
        options=list(QUALITY_METRICS),
        index=1,
        format_func=lambda value: QUALITY_METRICS[value],
        key="monitoring_species_quality_metric",
    )

    chart = (
        alt.Chart(species_quality)
        .mark_bar(
            color="#528263",
            cornerRadiusTopRight=3,
            cornerRadiusBottomRight=3,
        )
        .encode(
            x=alt.X(
                f"{metric}:Q",
                title=QUALITY_METRICS[metric],
                scale=alt.Scale(domain=[0, 1]),
                axis=alt.Axis(format="%"),
            ),
            y=alt.Y(
                "common_name_de:N",
                title=None,
                sort="-x",
            ),
            tooltip=[
                alt.Tooltip(
                    "common_name_de:N",
                    title="Species",
                ),
                alt.Tooltip(
                    f"{metric}:Q",
                    title=QUALITY_METRICS[metric],
                    format=".2%",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",",
                ),
                alt.Tooltip(
                    "median_coordinate_uncertainty:Q",
                    title="Median uncertainty (m)",
                    format=",.0f",
                ),
            ],
        )
        .properties(height=max(250, len(species_quality) * 28))
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    with st.expander("Detailed species quality metrics"):
        st.dataframe(
            species_quality.drop(
                columns=["species_key"],
            ),
            hide_index=True,
            use_container_width=True,
            column_config={
                "common_name_de": "Species",
                "scientific_name": "Scientific name",
                "observation_count": "Observations",
                "spatial_assignment_rate": (
                    st.column_config.NumberColumn(
                        "Spatial assignment",
                        format="percent",
                    )
                ),
                "individual_count_coverage": (
                    st.column_config.NumberColumn(
                        "Individual count coverage",
                        format="percent",
                    )
                ),
                "coordinate_uncertainty_coverage": (
                    st.column_config.NumberColumn(
                        "Uncertainty coverage",
                        format="percent",
                    )
                ),
                "median_coordinate_uncertainty": (
                    st.column_config.NumberColumn(
                        "Median uncertainty (m)",
                        format="%.0f",
                    )
                ),
                "invalid_individual_counts": ("Invalid individual counts"),
            },
        )


def render_provider_quality(
    provider_quality: pd.DataFrame,
) -> None:
    """Display quality indicators by GBIF dataset."""

    st.subheader("Data quality by source dataset")

    if provider_quality.empty:
        st.info("No source quality data available.")
        return

    minimum_records = st.number_input(
        "Minimum observations per dataset",
        min_value=1,
        value=100,
        step=100,
        key="monitoring_provider_min_records",
    )

    data = provider_quality.loc[
        provider_quality["observation_count"] >= minimum_records
    ].copy()

    st.caption(
        f"{len(data)} of {len(provider_quality)} datasets meet the selected threshold."
    )

    st.dataframe(
        data,
        hide_index=True,
        use_container_width=True,
        column_config={
            "dataset_key": "GBIF dataset key",
            "observation_count": "Observations",
            "spatial_assignment_rate": (
                st.column_config.ProgressColumn(
                    "Spatial assignment",
                    min_value=0,
                    max_value=1,
                    format="percent",
                )
            ),
            "individual_count_coverage": (
                st.column_config.ProgressColumn(
                    "Individual count coverage",
                    min_value=0,
                    max_value=1,
                    format="percent",
                )
            ),
            "coordinate_uncertainty_coverage": (
                st.column_config.ProgressColumn(
                    "Uncertainty coverage",
                    min_value=0,
                    max_value=1,
                    format="percent",
                )
            ),
            "median_coordinate_uncertainty": (
                st.column_config.NumberColumn(
                    "Median uncertainty (m)",
                    format="%.0f",
                )
            ),
            "invalid_individual_counts": ("Invalid individual counts"),
        },
    )


def render_quality(
    annual: pd.DataFrame,
) -> None:
    """Render the data quality monitoring dashboard."""

    years = sorted(annual["year"].dropna().astype(int).unique().tolist())

    year = st.selectbox(
        "Observation year",
        options=[None, *years],
        format_func=lambda value: "All years" if value is None else str(value),
        key="monitoring_quality_year",
    )

    summary = load_fact_quality(year=year)
    monthly = load_monthly_quality(year=year)
    species_quality = load_species_quality(year=year)
    provider_quality = load_provider_quality(year=year)
    assignments = load_grid_assignment_quality(year=year)

    render_fact_quality(summary)

    st.divider()

    render_quality_trends(monthly)

    st.divider()

    render_spatial_quality(assignments)

    st.divider()

    render_species_quality(species_quality)

    st.divider()

    render_provider_quality(provider_quality)
