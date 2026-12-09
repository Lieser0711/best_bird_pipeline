"""Explore historical birdwatching hotspots in Germany."""

from datetime import date

import streamlit as st
from components.charts import (
    render_hotspot_seasonal_pattern,
    render_hotspot_species_composition,
)
from components.filters import (
    select_hotspot,
    select_hotspot_metric,
    select_hotspot_min_active_days,
    select_month,
)
from components.kpis import (
    render_hotspot_analysis_kpis,
    render_hotspot_coverage_kpis,
    render_selected_hotspot_kpis,
)
from components.maps import (
    add_hotspot_markers,
    create_hotspot_map,
)
from components.metric_config import HOTSPOT_METRICS
from components.tables import render_top_hotspots
from services.database import load_grid_geometries
from services.queries import (
    load_hotspot_coverage,
    load_hotspot_metrics,
    load_hotspot_seasonal_pattern,
    load_hotspot_species,
)
from services.ranking import rank_hotspots
from streamlit_folium import st_folium

REFERENCE_START = date(2021, 1, 1)
REFERENCE_END = date(2025, 12, 31)

MAP_HEIGHT = 650

TOP_N = 5
MAP_HEIGHT = 650

st.set_page_config(
    page_title="Hotspots",
    page_icon="📍",
    layout="wide",
)

st.title("Birdwatching Hotspots")

st.markdown(
    "Discover regions with diverse historical bird observations across Germany."
)

st.caption(f"Historical reference period: {REFERENCE_START.year}–{REFERENCE_END.year}")


# Filter layout
month_column, metric_column, activity_column = st.columns([1, 2, 1])


# Temporal selection
with month_column:
    month = select_month()


# Metric selection
with metric_column:
    selected_metric = select_hotspot_metric()

metric_config = HOTSPOT_METRICS[selected_metric]


# Load hotspot metrics, coverage and grid geometries
try:
    with st.spinner("Loading hotspot metrics..."):
        grids = load_grid_geometries()

        metrics = load_hotspot_metrics(month)

        coverage = load_hotspot_coverage(
            month=month,
            reference_start=REFERENCE_START,
            reference_end=REFERENCE_END,
        )

except Exception as error:  # noqa: BLE001
    st.error(f"Could not load hotspot metrics: {error}")
    st.stop()


if metrics.empty:
    render_hotspot_coverage_kpis(coverage)
    st.info("No hotspot data available for the selected month.")
    st.stop()


# Observation activity filter
with activity_column:
    min_active_days = select_hotspot_min_active_days(
        max_active_days=int(metrics["active_observation_days"].max())
    )


# Filter eligible grids
eligible_metrics = metrics.loc[
    metrics["active_observation_days"] >= min_active_days
].copy()


# Rank eligible hotspots
ranking = rank_hotspots(
    metrics=metrics,
    grids=grids,
    selected_metric=selected_metric,
    min_active_days=min_active_days,
)


# Metric description
st.caption(metric_config["description"])


# Observation coverage
st.divider()

render_hotspot_coverage_kpis(coverage)


# Hotspot analysis overview
st.divider()

render_hotspot_analysis_kpis(
    metrics=metrics,
    eligible_metrics=eligible_metrics,
    min_active_days=min_active_days,
)


# Hotspot map and ranking
st.divider()

st.subheader("Explore hotspots")

st.caption(metric_config["description"])

if eligible_metrics.empty:
    st.warning("No grids meet the selected minimum observation activity threshold.")

elif ranking.empty:
    st.warning("The selected metric is unavailable for all eligible grids.")


map_column, ranking_column = st.columns(
    [3, 2],
    gap="large",
)


# Map
with map_column:
    with st.spinner("Preparing hotspot map..."):
        hotspot_map = create_hotspot_map(
            grids=grids,
            metrics=metrics,
            selected_metric=selected_metric,
            min_active_days=min_active_days,
        )

        add_hotspot_markers(
            map_object=hotspot_map,
            ranking=ranking,
            selected_metric=selected_metric,
            top_n=TOP_N,
        )

    st_folium(
        hotspot_map,
        height=MAP_HEIGHT,
        use_container_width=True,
        returned_objects=[],
        key="hotspot_map",
    )

    st.caption(
        "Numbered markers indicate the highest-ranked "
        "grid cells for the selected metric."
    )


# Ranking
with ranking_column:
    render_top_hotspots(
        ranking=ranking,
        selected_metric=selected_metric,
        top_n=TOP_N,
    )


st.caption(
    "Diversity metrics are based on historical "
    "observation reports of the 12 selected bird species."
)


# Selected hotspot details
st.divider()

st.header("Explore a hotspot")

st.markdown(
    "Discover which bird species are reported in a "
    "selected area and how its diversity changes "
    "throughout the year."
)

if ranking.empty:
    st.info("No eligible hotspots are available for further exploration.")

else:
    selected_grid_id = select_hotspot(ranking)

    if selected_grid_id is not None:
        selected_hotspot = ranking.loc[ranking["grid_id"] == selected_grid_id].iloc[0]

        render_selected_hotspot_kpis(selected_hotspot)

        try:
            with st.spinner("Loading hotspot details..."):
                hotspot_species = load_hotspot_species(
                    grid_id=selected_grid_id,
                    month=month,
                )

                hotspot_seasonal = load_hotspot_seasonal_pattern(
                    grid_id=selected_grid_id,
                )

        except Exception as error:  # noqa: BLE001
            st.error(f"Could not load hotspot details: {error}")
            st.stop()

        species_column, seasonal_column = st.columns(
            2,
            gap="large",
        )

        with species_column:
            render_hotspot_species_composition(hotspot_species)

        with seasonal_column:
            render_hotspot_seasonal_pattern(
                metrics=hotspot_seasonal,
                selected_month=month,
                min_active_days=min_active_days,
            )

        with st.expander("Detailed species composition"):
            st.dataframe(
                hotspot_species[
                    [
                        "common_name_de",
                        "scientific_name",
                        "observation_count",
                        "relative_observation_share",
                        "detection_frequency",
                        "mean_individual_count",
                        "individual_count_coverage",
                    ]
                ],
                hide_index=True,
                use_container_width=True,
                column_config={
                    "common_name_de": "Species",
                    "scientific_name": "Scientific name",
                    "observation_count": "Reports",
                    "relative_observation_share": (
                        st.column_config.NumberColumn(
                            "Observation share",
                            format="percent",
                        )
                    ),
                    "detection_frequency": (
                        st.column_config.NumberColumn(
                            "Detection frequency",
                            format="percent",
                        )
                    ),
                    "mean_individual_count": (
                        st.column_config.NumberColumn(
                            "Mean individuals",
                            format="%.1f",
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


# Expander with additional information
with st.expander("Detailed hotspot ranking"):
    display_columns = list(
        dict.fromkeys(
            [
                "rank",
                "grid_id",
                "state_name",
                "district_name",
                "municipality_name",
                selected_metric,
                "unique_species",
                "avg_daily_species_richness",
                "max_daily_species_richness",
                "species_evenness",
                "active_observation_days",
                "total_observations",
                "years_with_observations",
            ]
        )
    )

    st.dataframe(
        ranking[display_columns],
        hide_index=True,
        use_container_width=True,
    )
