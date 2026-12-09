"""Overview components for the data monitoring dashboard."""

import calendar

import altair as alt
import pandas as pd
import streamlit as st


def format_count(value: object) -> str:
    """Format a numeric count for display."""

    if pd.isna(value):
        return "—"

    return f"{int(value):,}"


def format_percentage(value: object) -> str:
    """Format a ratio as a percentage."""

    if pd.isna(value):
        return "—"

    return f"{float(value):.1%}"


def format_date(value: object) -> str:
    """Format a date for display."""

    if pd.isna(value):
        return "—"

    return pd.Timestamp(value).strftime("%d %b %Y")


def render_summary_kpis(
    summary: pd.DataFrame,
) -> None:
    """Render the main monitoring indicators."""

    if summary.empty:
        st.info("No monitoring data available.")
        return

    row = summary.iloc[0]

    st.subheader("Data inventory")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total observations",
        format_count(row["total_observations"]),
    )

    col2.metric(
        "Observed species",
        format_count(row["observed_species"]),
    )

    col3.metric(
        "Observation days",
        format_count(row["observation_days"]),
    )

    col4.metric(
        "Active grid cells",
        format_count(row["active_grids"]),
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "First observation",
        format_date(row["first_observation_date"]),
    )

    col2.metric(
        "Latest observation",
        format_date(row["last_observation_date"]),
    )

    col3.metric(
        "Data providers",
        format_count(row["data_providers"]),
    )

    st.caption(
        "Latest extraction timestamp represented in DuckDB: "
        f"{format_date(row['last_extraction_at'])}"
    )


def render_quality_summary(
    summary: pd.DataFrame,
) -> None:
    """Render key data quality indicators."""

    if summary.empty:
        return

    row = summary.iloc[0]

    st.subheader("Data quality at a glance")

    col1, col2, col3 = st.columns(3)

    total = int(row["total_observations"])
    assigned = int(row["spatially_assigned_observations"])
    unassigned = total - assigned

    with col1:
        rate = row["spatial_assignment_rate"]

        st.metric(
            "Spatial assignment rate",
            format_percentage(rate),
        )

        if pd.notna(rate):
            st.progress(float(rate))

        st.caption(f"{assigned:,} observations assigned to a grid.")

    with col2:
        rate = row["individual_count_coverage"]

        st.metric(
            "Individual count coverage",
            format_percentage(rate),
        )

        if pd.notna(rate):
            st.progress(float(rate))

        st.caption("Observations with a valid individual count.")

    with col3:
        st.metric(
            "Unassigned observations",
            format_count(unassigned),
        )

        st.caption("Observations without a matching grid cell.")


def render_annual_observations(
    annual: pd.DataFrame,
) -> None:
    """Visualize annual observation volumes."""

    st.subheader("Annual observation volume")

    if annual.empty:
        st.info("No annual observation data available.")
        return

    data = annual.copy()
    data["year_label"] = data["year"].astype(str)

    chart = (
        alt.Chart(data)
        .mark_bar(
            color="#528263",
            cornerRadiusTopLeft=4,
            cornerRadiusTopRight=4,
        )
        .encode(
            x=alt.X(
                "year_label:N",
                title=None,
                sort="ascending",
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y(
                "observation_count:Q",
                title="Observations",
                axis=alt.Axis(format="~s"),
            ),
            tooltip=[
                alt.Tooltip(
                    "year_label:N",
                    title="Year",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",",
                ),
                alt.Tooltip(
                    "observation_days:Q",
                    title="Observation days",
                ),
                alt.Tooltip(
                    "active_grids:Q",
                    title="Active grids",
                    format=",",
                ),
                alt.Tooltip(
                    "data_providers:Q",
                    title="Data providers",
                ),
            ],
        )
        .properties(height=280)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "Changes in observation volume may reflect changes "
        "in reporting activity or data availability rather "
        "than changes in bird populations."
    )


def render_monthly_observations(
    monthly: pd.DataFrame,
) -> None:
    """Visualize monthly observation volumes."""

    st.subheader("Monthly observation volume")

    if monthly.empty:
        st.info("No monthly observation data available.")
        return

    data = monthly.copy()
    data["month_start"] = pd.to_datetime(data["month_start"])

    # Include missing months between the first and last
    # available observation month.
    months = pd.DataFrame(
        {
            "month_start": pd.date_range(
                start=data["month_start"].min(),
                end=data["month_start"].max(),
                freq="MS",
            )
        }
    )

    data = months.merge(
        data,
        on="month_start",
        how="left",
    )

    chart = (
        alt.Chart(data)
        .mark_bar(color="#528263")
        .encode(
            x=alt.X(
                "month_start:T",
                title=None,
                axis=alt.Axis(format="%b %Y"),
            ),
            y=alt.Y(
                "observation_count:Q",
                title="Observations",
                axis=alt.Axis(format="~s"),
            ),
            tooltip=[
                alt.Tooltip(
                    "month_start:T",
                    title="Month",
                    format="%B %Y",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",",
                ),
                alt.Tooltip(
                    "observation_days:Q",
                    title="Observation days",
                ),
                alt.Tooltip(
                    "active_grids:Q",
                    title="Active grids",
                    format=",",
                ),
            ],
        )
        .properties(height=280)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    missing_months = data[data["observation_count"].isna()]

    if not missing_months.empty:
        st.warning(
            f"{len(missing_months)} months without observation records were identified."
        )


def render_annual_coverage_table(
    annual: pd.DataFrame,
) -> None:
    """Display annual coverage and quality metrics."""

    st.subheader("Annual data coverage")

    if annual.empty:
        st.info("No annual coverage data available.")
        return

    data = annual.copy()

    data["calendar_days"] = data["year"].map(
        lambda year: 366 if calendar.isleap(int(year)) else 365
    )

    data["observation_day_coverage"] = data["observation_days"] / data["calendar_days"]

    columns = [
        "year",
        "observation_count",
        "observation_days",
        "calendar_days",
        "observation_day_coverage",
        "observed_species",
        "active_grids",
        "data_providers",
        "spatial_assignment_rate",
        "individual_count_coverage",
    ]

    st.dataframe(
        data[columns],
        hide_index=True,
        use_container_width=True,
        column_config={
            "year": st.column_config.NumberColumn(
                "Year",
                format="%d",
            ),
            "observation_count": "Observations",
            "observation_days": "Observation days",
            "calendar_days": "Calendar days",
            "observation_day_coverage": (
                st.column_config.ProgressColumn(
                    "Day coverage",
                    min_value=0,
                    max_value=1,
                    format="percent",
                )
            ),
            "observed_species": "Species",
            "active_grids": "Active grids",
            "data_providers": "Data providers",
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
        },
    )

    st.caption(
        "Day coverage measures the proportion of calendar "
        "days with at least one observation record. "
        "It does not verify ingestion completeness. "
        "Partial years are evaluated against the full "
        "calendar year."
    )


def render_overview(
    summary: pd.DataFrame,
    annual: pd.DataFrame,
    monthly: pd.DataFrame,
) -> None:
    """Render the complete monitoring overview."""

    render_summary_kpis(summary)

    st.divider()

    render_quality_summary(summary)

    st.divider()

    render_annual_observations(annual)
    render_monthly_observations(monthly)

    st.divider()

    render_annual_coverage_table(annual)
