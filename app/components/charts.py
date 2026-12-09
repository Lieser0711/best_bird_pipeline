"""Reusable analytical chart components."""

import calendar

import altair as alt
import pandas as pd
import streamlit as st
from components.metric_config import HOTSPOT_METRICS

SEASONAL_METRICS = {
    "detection_frequency": {
        "label": "Detection frequency",
        "format": ".1%",
        "percentage": True,
    },
    "observation_count": {
        "label": "Reported observations",
        "format": ",.0f",
        "percentage": False,
    },
    "mean_individual_count": {
        "label": "Mean individual count",
        "format": ".1f",
        "percentage": False,
    },
    "relative_observation_share": {
        "label": "Relative observation share",
        "format": ".1%",
        "percentage": True,
    },
}


def render_seasonal_pattern(
    metrics: pd.DataFrame,
    selected_month: int,
) -> None:
    """Render the historical seasonal pattern of a bird species."""

    st.subheader("Seasonal detection pattern")

    metric_column = st.selectbox(
        "Seasonal metric",
        options=list(SEASONAL_METRICS),
        format_func=lambda value: SEASONAL_METRICS[value]["label"],
        key="find_bird_seasonal_metric",
    )

    config = SEASONAL_METRICS[metric_column]

    months = pd.DataFrame(
        {
            "month": range(1, 13),
        }
    )

    chart_data = months.merge(
        metrics,
        on="month",
        how="left",
        validate="one_to_one",
    )

    chart_data["month_name"] = chart_data["month"].map(
        lambda value: calendar.month_abbr[value]
    )

    if chart_data[metric_column].notna().sum() == 0:
        st.info("No data available for the selected metric.")
        return

    y_scale = alt.Scale(domain=[0, 1]) if config["percentage"] else alt.Scale(zero=True)

    chart = (
        alt.Chart(chart_data)
        .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X(
                "month_name:N",
                title=None,
                sort=list(calendar.month_abbr)[1:],
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y(
                f"{metric_column}:Q",
                title=config["label"],
                scale=y_scale,
                axis=alt.Axis(format=config["format"]),
            ),
            color=alt.condition(
                alt.datum.month == selected_month,
                alt.value("#245B38"),
                alt.value("#9BC6A5"),
            ),
            tooltip=[
                alt.Tooltip(
                    "month_name:N",
                    title="Month",
                ),
                alt.Tooltip(
                    f"{metric_column}:Q",
                    title=config["label"],
                    format=config["format"],
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",.0f",
                ),
                alt.Tooltip(
                    "active_grid_days:Q",
                    title="Active grid-days",
                    format=",.0f",
                ),
                alt.Tooltip(
                    "grids_with_detections:Q",
                    title="Grids with detections",
                    format=",.0f",
                ),
            ],
        )
        .properties(height=300)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    if metric_column == "detection_frequency":
        st.caption(
            "Proportion of active grid-days on which the "
            "selected species was reported, aggregated "
            "across Germany."
        )

    st.caption(
        "The highlighted month corresponds to the "
        "current map selection. Missing months indicate "
        "unavailable values rather than zero observations."
    )


def render_local_seasonal_pattern(
    local_metrics: pd.DataFrame,
    national_metrics: pd.DataFrame,
    selected_month: int,
    min_active_days: int,
) -> None:
    """Compare local and national seasonal detection patterns."""

    st.markdown("**Seasonal pattern in the selected area**")

    if local_metrics.empty:
        st.info("No historical observation data available for this area.")
        return

    months = pd.DataFrame(
        {
            "month": range(1, 13),
        }
    )

    local = months.merge(
        local_metrics[
            [
                "month",
                "detection_frequency",
                "active_observation_days",
            ]
        ],
        on="month",
        how="left",
    )

    national = months.merge(
        national_metrics[
            [
                "month",
                "detection_frequency",
            ]
        ],
        on="month",
        how="left",
    )

    local["activity_status"] = "Sufficient activity"

    local.loc[
        local["active_observation_days"] < min_active_days,
        "activity_status",
    ] = "Low activity"

    local.loc[
        local["active_observation_days"].isna(),
        "activity_status",
    ] = "No data"

    month_labels = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]

    month_mapping = dict(enumerate(month_labels, start=1))

    local["month_label"] = local["month"].map(month_mapping)

    national["month_label"] = national["month"].map(month_mapping)

    x_axis = alt.X(
        "month_label:N",
        sort=month_labels,
        title=None,
        axis=alt.Axis(labelAngle=0),
    )

    y_axis = alt.Y(
        "detection_frequency:Q",
        title="Detection frequency",
        scale=alt.Scale(domain=[0, 1]),
        axis=alt.Axis(format="%"),
    )

    local_bars = (
        alt.Chart(local)
        .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=x_axis,
            y=y_axis,
            color=alt.condition(
                alt.datum.month == selected_month,
                alt.value("#245B38"),
                alt.value("#9BC6A5"),
            ),
            opacity=alt.condition(
                alt.datum.activity_status == "Low activity",
                alt.value(0.35),
                alt.value(1.0),
            ),
            tooltip=[
                alt.Tooltip(
                    "month_label:N",
                    title="Month",
                ),
                alt.Tooltip(
                    "detection_frequency:Q",
                    title="Local detection frequency",
                    format=".1%",
                ),
                alt.Tooltip(
                    "active_observation_days:Q",
                    title="Active days",
                    format=".0f",
                ),
                alt.Tooltip(
                    "activity_status:N",
                    title="Data status",
                ),
            ],
        )
    )

    national_line = (
        alt.Chart(national)
        .mark_line(
            color="#82929d",
            strokeDash=[5, 3],
            strokeWidth=2,
            point=True,
        )
        .encode(
            x=x_axis,
            y=y_axis,
            tooltip=[
                alt.Tooltip(
                    "month_label:N",
                    title="Month",
                ),
                alt.Tooltip(
                    "detection_frequency:Q",
                    title="Germany overall",
                    format=".1%",
                ),
            ],
        )
    )

    chart = alt.layer(local_bars, national_line).properties(height=280)

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "Green bars: selected area. "
        "Dashed line: Germany overall. "
        "Faded bars indicate insufficient observation activity. "
        "Missing values indicate unavailable data."
    )


def render_hotspot_species_composition(
    species: pd.DataFrame,
) -> None:
    """Visualize the relative composition of observation reports."""

    st.subheader("Species composition")

    if species.empty:
        st.info("No species observations available.")
        return

    chart = (
        alt.Chart(species)
        .mark_bar(
            color="#528263",
            cornerRadiusEnd=3,
        )
        .encode(
            x=alt.X(
                "relative_observation_share:Q",
                title="Share of observation reports",
                axis=alt.Axis(format=".0%"),
                scale=alt.Scale(domain=[0, 1]),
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
                    "scientific_name:N",
                    title="Scientific name",
                ),
                alt.Tooltip(
                    "relative_observation_share:Q",
                    title="Observation share",
                    format=".1%",
                ),
                alt.Tooltip(
                    "detection_frequency:Q",
                    title="Detection frequency",
                    format=".1%",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observation reports",
                    format=",d",
                ),
                alt.Tooltip(
                    "mean_individual_count:Q",
                    title="Mean individuals",
                    format=".1f",
                ),
            ],
        )
        .properties(height=340)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "Relative distribution of observation reports across the reported bird species."
    )


def render_hotspot_seasonal_pattern(
    metrics: pd.DataFrame,
    selected_month: int,
    min_active_days: int,
) -> None:
    """Visualize seasonal diversity and observation activity."""

    st.subheader("Seasonal diversity")

    selected_metric = st.selectbox(
        "Seasonal metric",
        options=list(HOTSPOT_METRICS),
        format_func=lambda metric: HOTSPOT_METRICS[metric]["label"],
        key="hotspot_seasonal_metric",
    )

    metric_config = HOTSPOT_METRICS[selected_metric]

    # Create a complete calendar
    months = pd.DataFrame(
        {
            "month": range(1, 13),
            "month_label": [calendar.month_abbr[month] for month in range(1, 13)],
        }
    )

    # Preserve months without observation data
    chart_data = months.merge(
        metrics,
        on="month",
        how="left",
        validate="one_to_one",
    )

    chart_data["is_selected_month"] = chart_data["month"] == selected_month

    chart_data["has_sufficient_activity"] = (
        chart_data["active_observation_days"].ge(min_active_days).fillna(False)
    )

    # Use fixed bounds for metrics with a natural maximum
    if metric_config["vmax"] is not None:
        y_scale = alt.Scale(domain=[0, metric_config["vmax"]])
    else:
        y_scale = alt.Scale(zero=True)

    chart = (
        alt.Chart(chart_data)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            x=alt.X(
                "month_label:N",
                title=None,
                sort=list(calendar.month_abbr)[1:],
            ),
            y=alt.Y(
                f"{selected_metric}:Q",
                title=metric_config["label"],
                scale=y_scale,
            ),
            color=alt.condition(
                alt.datum.is_selected_month,
                alt.value("#245B38"),
                alt.value("#9BC6A5"),
            ),
            opacity=alt.condition(
                alt.datum.has_sufficient_activity,
                alt.value(1.0),
                alt.value(0.35),
            ),
            tooltip=[
                alt.Tooltip(
                    "month_label:N",
                    title="Month",
                ),
                alt.Tooltip(
                    f"{selected_metric}:Q",
                    title=metric_config["label"],
                    format=".2f",
                ),
                alt.Tooltip(
                    "active_observation_days:Q",
                    title="Active observation days",
                    format=",d",
                ),
                alt.Tooltip(
                    "total_observations:Q",
                    title="Observation reports",
                    format=",d",
                ),
                alt.Tooltip(
                    "years_with_observations:Q",
                    title="Years with observations",
                ),
            ],
        )
        .properties(height=300)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "The selected month is highlighted. "
        "Faded bars indicate months below the selected "
        "observation activity threshold. "
        "Missing values are not displayed as zero."
    )
