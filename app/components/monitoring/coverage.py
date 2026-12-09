"""Temporal and spatial data coverage visualizations."""

import calendar
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st
from services.monitoring.queries import load_grid_activity

REFERENCE_START = date(2021, 1, 1)
REFERENCE_END = date(2025, 12, 31)

MONTH_LABELS = list(calendar.month_abbr)[1:]

COVERAGE_METRICS = {
    "observation_count": "Observation count",
    "observation_days": "Observation days",
    "active_grids": "Active grid cells",
    "data_providers": "Data providers",
    "individual_count_coverage": "Individual count coverage",
}

PERCENTAGE_METRICS = {
    "observation_day_coverage",
    "individual_count_coverage",
}


def create_monthly_calendar(
    reference_start: date,
    reference_end: date,
) -> pd.DataFrame:
    """Create all expected calendar months."""

    months = pd.period_range(
        start=reference_start,
        end=reference_end,
        freq="M",
    )

    data = pd.DataFrame(
        {
            "month_start": months.to_timestamp(),
        }
    )

    data["year"] = data["month_start"].dt.year
    data["month"] = data["month_start"].dt.month
    data["month_label"] = data["month_start"].dt.strftime("%b")

    data["calendar_days"] = data["month_start"].dt.days_in_month

    return data


def prepare_monthly_coverage(
    monthly: pd.DataFrame,
    reference_start: date,
    reference_end: date,
) -> pd.DataFrame:
    """Align observed monthly metrics with expected months."""

    calendar_data = create_monthly_calendar(
        reference_start,
        reference_end,
    )

    data = monthly.copy()

    data["month_start"] = pd.to_datetime(data["month_start"])

    data = data.drop(
        columns=[
            "year",
            "month",
            "calendar_days",
            "observation_day_coverage",
        ],
        errors="ignore",
    )

    result = calendar_data.merge(
        data,
        on="month_start",
        how="left",
        validate="one_to_one",
    )

    result["has_records"] = result["observation_count"].notna()

    result["observation_day_coverage"] = (
        result["observation_days"] / result["calendar_days"]
    )

    return result


def render_monthly_heatmap(
    data: pd.DataFrame,
    metric: str,
    metric_label: str,
) -> None:
    """Render a year-by-month coverage heatmap."""

    chart_data = data.copy()

    percentage = metric in PERCENTAGE_METRICS

    chart_data["year_label"] = chart_data["year"].astype(str)

    chart_data["metric_label"] = chart_data[metric].map(
        lambda value: (
            "—"
            if pd.isna(value)
            else (f"{value:.0%}" if percentage else f"{value:,.0f}")
        )
    )

    chart_data["data_status"] = chart_data["has_records"].map(
        {
            True: "Records available",
            False: "No records in DuckDB",
        }
    )

    color_scale = (
        alt.Scale(
            scheme="greens",
            domain=[0, 1],
        )
        if percentage
        else alt.Scale(
            scheme="greens",
            zero=True,
        )
    )

    base = alt.Chart(chart_data).encode(
        x=alt.X(
            "month_label:N",
            sort=MONTH_LABELS,
            title=None,
            axis=alt.Axis(labelAngle=0),
        ),
        y=alt.Y(
            "year_label:N",
            sort="ascending",
            title=None,
        ),
    )

    background = base.mark_rect(
        color="#d4d7d4",
        stroke="white",
        strokeWidth=1,
    )

    cells = (
        base.transform_filter(f"isValid(datum.{metric})")
        .mark_rect(
            stroke="white",
            strokeWidth=1,
        )
        .encode(
            color=alt.Color(
                f"{metric}:Q",
                title=metric_label,
                scale=color_scale,
                legend=alt.Legend(format=".0%" if percentage else ",.0f"),
            ),
        )
    )

    max_value = chart_data[metric].max()

    text_threshold = float(max_value) * 0.6 if pd.notna(max_value) else 0

    if percentage:
        text_threshold = 0.6

    labels = base.mark_text(
        fontSize=11,
    ).encode(
        text="metric_label:N",
        color=alt.condition(
            f"datum.{metric} > {text_threshold}",
            alt.value("white"),
            alt.value("#263b2b"),
        ),
    )

    tooltips = [
        alt.Tooltip(
            "year_label:N",
            title="Year",
        ),
        alt.Tooltip(
            "month_label:N",
            title="Month",
        ),
        alt.Tooltip(
            f"{metric}:Q",
            title=metric_label,
            format=".1%" if percentage else ",.0f",
        ),
        alt.Tooltip(
            "data_status:N",
            title="Data status",
        ),
    ]

    chart = (
        alt.layer(background, cells, labels)
        .encode(tooltip=tooltips)
        .properties(
            height=max(
                150,
                chart_data["year"].nunique() * 40,
            ),
        )
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )


def render_temporal_coverage(
    monthly: pd.DataFrame,
    reference_start: date,
    reference_end: date,
) -> None:
    """Render temporal coverage across all selected species."""

    st.subheader("Temporal coverage")

    data = prepare_monthly_coverage(
        monthly=monthly,
        reference_start=reference_start,
        reference_end=reference_end,
    )

    expected_months = len(data)
    observed_months = int(data["has_records"].sum())

    expected_days = int(data["calendar_days"].sum())

    observed_days = int(data["observation_days"].sum())

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Months with records",
        f"{observed_months} / {expected_months}",
    )

    col2.metric(
        "Days with records",
        f"{observed_days:,} / {expected_days:,}",
    )

    col3.metric(
        "Observation day coverage",
        f"{observed_days / expected_days:.1%}",
    )

    metrics = {
        "observation_day_coverage": "Observation day coverage",
        "observation_count": "Observation count",
        "observation_days": "Observation days",
        "observed_species": "Observed species",
        "active_grids": "Active grid cells",
        "data_providers": "Data providers",
    }

    metric = st.selectbox(
        "Coverage metric",
        options=list(metrics),
        format_func=lambda value: metrics[value],
        key="monitoring_temporal_metric",
    )

    render_monthly_heatmap(
        data=data,
        metric=metric,
        metric_label=metrics[metric],
    )

    missing = data.loc[
        ~data["has_records"],
        ["year", "month_label"],
    ]

    if not missing.empty:
        st.warning(
            f"{len(missing)} expected months contain no observation records in DuckDB."
        )

        st.dataframe(
            missing,
            hide_index=True,
            use_container_width=True,
        )

    st.caption(
        "Observation day coverage measures days with "
        "at least one observation record. It does not "
        "confirm successful ingestion of every partition."
    )


def prepare_species_coverage(
    species_monthly: pd.DataFrame,
    monthly: pd.DataFrame,
    species_key: int,
    reference_start: date,
    reference_end: date,
) -> pd.DataFrame:
    """Distinguish species absence from missing monthly records."""

    overall = prepare_monthly_coverage(
        monthly=monthly,
        reference_start=reference_start,
        reference_end=reference_end,
    )

    selected = species_monthly.loc[species_monthly["species_key"] == species_key].copy()

    selected["month_start"] = pd.to_datetime(selected["month_start"])

    metric_columns = list(COVERAGE_METRICS)

    data = overall[
        [
            "month_start",
            "year",
            "month",
            "month_label",
            "has_records",
        ]
    ].merge(
        selected[["month_start", *metric_columns]],
        on="month_start",
        how="left",
        validate="one_to_one",
    )

    count_columns = [
        "observation_count",
        "observation_days",
        "active_grids",
        "data_providers",
    ]

    available = data["has_records"]

    data.loc[available, count_columns] = data.loc[available, count_columns].fillna(0)

    return data


def render_species_coverage(
    species: pd.DataFrame,
    species_monthly: pd.DataFrame,
    monthly: pd.DataFrame,
    reference_start: date,
    reference_end: date,
) -> None:
    """Render monthly coverage for a selected species."""

    st.subheader("Species coverage")

    if species.empty:
        st.info("No species reference data available.")
        return

    species_names = species.set_index("species_key")["common_name_de"].to_dict()

    col1, col2 = st.columns(2)

    with col1:
        species_key = st.selectbox(
            "Species",
            options=list(species_names),
            format_func=lambda key: species_names[key],
            key="monitoring_species",
        )

    with col2:
        metric = st.selectbox(
            "Species metric",
            options=list(COVERAGE_METRICS),
            format_func=lambda value: COVERAGE_METRICS[value],
            key="monitoring_species_metric",
        )

    data = prepare_species_coverage(
        species_monthly=species_monthly,
        monthly=monthly,
        species_key=species_key,
        reference_start=reference_start,
        reference_end=reference_end,
    )

    total_observations = data["observation_count"].sum(min_count=1)

    months_with_reports = int((data["observation_count"] > 0).sum())

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Total observations",
        (f"{total_observations:,.0f}" if pd.notna(total_observations) else "—"),
    )

    col2.metric(
        "Months with species reports",
        months_with_reports,
    )

    col3.metric(
        "Years with species reports",
        data.loc[
            data["observation_count"] > 0,
            "year",
        ].nunique(),
    )

    render_monthly_heatmap(
        data=data,
        metric=metric,
        metric_label=COVERAGE_METRICS[metric],
    )

    st.caption(
        "Zero indicates no records of the selected species "
        "in a month with other observation records. "
        "Missing values indicate unavailable or undefined "
        "metrics. Zero records do not imply species absence."
    )


def render_annual_species_comparison(
    annual_species: pd.DataFrame,
    species: pd.DataFrame,
    monthly: pd.DataFrame,
    reference_start: date,
    reference_end: date,
) -> None:
    """Compare annual observation metrics across species."""

    st.subheader("Annual species comparison")

    metric = st.selectbox(
        "Comparison metric",
        options=list(COVERAGE_METRICS),
        format_func=lambda value: COVERAGE_METRICS[value],
        key="monitoring_species_comparison_metric",
    )

    years = pd.DataFrame(
        {
            "year": range(
                reference_start.year,
                reference_end.year + 1,
            )
        }
    )

    expected = species[["species_key", "common_name_de"]].merge(
        years,
        how="cross",
    )

    data = expected.merge(
        annual_species[["species_key", "year", *COVERAGE_METRICS]],
        on=["species_key", "year"],
        how="left",
        validate="one_to_one",
    )

    available_years = monthly["year"].unique()

    if metric != "individual_count_coverage":
        available = data["year"].isin(available_years)

        data.loc[available, metric] = data.loc[available, metric].fillna(0)

    data["year_label"] = data["year"].astype(str)

    percentage = metric in PERCENTAGE_METRICS

    chart = (
        alt.Chart(data)
        .mark_rect(
            stroke="white",
            strokeWidth=1,
        )
        .encode(
            x=alt.X(
                "year_label:N",
                title=None,
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y(
                "common_name_de:N",
                title=None,
                sort="ascending",
            ),
            color=alt.Color(
                f"{metric}:Q",
                title=COVERAGE_METRICS[metric],
                scale=(
                    alt.Scale(
                        scheme="greens",
                        domain=[0, 1],
                    )
                    if percentage
                    else alt.Scale(
                        scheme="greens",
                        zero=True,
                    )
                ),
                legend=alt.Legend(format=".0%" if percentage else ",.0f"),
            ),
            tooltip=[
                alt.Tooltip(
                    "common_name_de:N",
                    title="Species",
                ),
                alt.Tooltip(
                    "year_label:N",
                    title="Year",
                ),
                alt.Tooltip(
                    f"{metric}:Q",
                    title=COVERAGE_METRICS[metric],
                    format=".1%" if percentage else ",.0f",
                ),
            ],
        )
        .properties(
            height=max(250, len(species) * 30),
        )
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "Absolute observation volumes are not directly "
        "comparable as measures of population abundance."
    )


def render_spatial_coverage(
    reference_start: date,
    reference_end: date,
) -> None:
    """Analyze spatial observation activity and thresholds."""

    st.subheader("Spatial observation activity")

    month = st.selectbox(
        "Calendar month",
        options=list(range(1, 13)),
        index=5,
        format_func=lambda value: calendar.month_name[value],
        key="monitoring_spatial_month",
    )

    data = load_grid_activity(
        reference_start=reference_start,
        reference_end=reference_end,
        month=month,
    )

    if data.empty:
        st.info("No grid reference data available.")
        return

    total_grids = len(data)

    active_grids = int((data["active_observation_days"] > 0).sum())

    max_days = int(data["active_observation_days"].max())

    slider_max = max(2, max_days)

    threshold = st.slider(
        "Minimum active observation days",
        min_value=1,
        max_value=slider_max,
        value=min(10, slider_max),
        key="monitoring_activity_threshold",
    )

    eligible = data.loc[data["active_observation_days"] >= threshold]

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total grid cells",
        f"{total_grids:,}",
    )

    col2.metric(
        "Active grid cells",
        f"{active_grids:,}",
    )

    col3.metric(
        "Eligible grid cells",
        f"{len(eligible):,}",
    )

    col4.metric(
        "Eligible share",
        f"{len(eligible) / total_grids:.1%}",
    )

    histogram = (
        alt.Chart(data)
        .mark_bar(color="#528263")
        .encode(
            x=alt.X(
                "active_observation_days:Q",
                bin=alt.Bin(step=5),
                title="Active observation days",
            ),
            y=alt.Y(
                "count():Q",
                title="Grid cells",
            ),
            tooltip=[
                alt.Tooltip(
                    "active_observation_days:Q",
                    bin=alt.Bin(step=5),
                    title="Active days",
                ),
                alt.Tooltip(
                    "count():Q",
                    title="Grid cells",
                ),
            ],
        )
    )

    threshold_data = pd.DataFrame(
        {
            "threshold": [threshold],
        }
    )

    threshold_line = (
        alt.Chart(threshold_data)
        .mark_rule(
            color="#d97706",
            strokeWidth=2,
            strokeDash=[5, 3],
        )
        .encode(
            x="threshold:Q",
            tooltip=[
                alt.Tooltip(
                    "threshold:Q",
                    title="Minimum active days",
                )
            ],
        )
    )

    chart = alt.layer(histogram, threshold_line).properties(height=280)

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "Active days are distinct calendar dates with "
        "at least one record of any selected species "
        "within a grid cell."
    )

    thresholds = sorted({1, 5, 10, 20, 30, 50, 75, 100, threshold})

    sensitivity = pd.DataFrame(
        [
            {
                "min_active_days": value,
                "eligible_grids": int((data["active_observation_days"] >= value).sum()),
            }
            for value in thresholds
        ]
    )

    sensitivity["eligible_share"] = sensitivity["eligible_grids"] / total_grids

    sensitivity["excluded_grids"] = total_grids - sensitivity["eligible_grids"]

    st.markdown("**Activity threshold sensitivity**")

    st.dataframe(
        sensitivity,
        hide_index=True,
        use_container_width=True,
        column_config={
            "min_active_days": "Minimum active days",
            "eligible_grids": "Eligible grids",
            "excluded_grids": "Excluded grids",
            "eligible_share": st.column_config.ProgressColumn(
                "Eligible share",
                min_value=0,
                max_value=1,
                format="percent",
            ),
        },
    )


def render_coverage(
    monthly: pd.DataFrame,
    species: pd.DataFrame,
    species_monthly: pd.DataFrame,
    species_annual: pd.DataFrame,
) -> None:
    """Render the complete data coverage dashboard."""

    st.caption(
        f"Historical reference period: "
        f"{REFERENCE_START:%d %b %Y} – "
        f"{REFERENCE_END:%d %b %Y}"
    )

    render_temporal_coverage(
        monthly=monthly,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    )

    st.divider()

    render_species_coverage(
        species=species,
        species_monthly=species_monthly,
        monthly=monthly,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    )

    st.divider()

    render_annual_species_comparison(
        annual_species=species_annual,
        species=species,
        monthly=monthly,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    )

    st.divider()

    render_spatial_coverage(
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    )
