"""Find a Bird dashboard."""

import math

import streamlit as st
from components.charts import render_local_seasonal_pattern, render_seasonal_pattern
from components.filters import select_month, select_species
from components.kpis import render_find_bird_kpis
from components.maps import (
    add_choropleth_layer,
    add_data_status_legend,
    add_ranked_area_markers,
    add_selected_grid_layer,
    calculate_color_scale_max,
    create_base_map,
    fit_map_to_grids,
)
from components.metric_config import FIND_BIRD_METRICS
from components.selected_area import render_selected_area
from components.tables import render_top_observation_areas
from services.database import load_grid_geometries
from services.queries import (
    load_find_bird_metrics,
    load_find_bird_seasonal_pattern,
    load_local_seasonal_pattern,
    load_observation_coverage,
    load_species,
)
from services.ranking import rank_observation_areas
from services.spatial import find_grid_at_location
from streamlit_folium import st_folium

# Page configuration
st.set_page_config(
    page_title="Find a Bird",
    page_icon="🐦",
    layout="wide",
)

TOP_N = 5
DEFAULT_MIN_ACTIVE_DAYS = 10
MAP_HEIGHT = 650


# Initialize map selection state
if "find_bird_selected_grid" not in st.session_state:
    st.session_state["find_bird_selected_grid"] = None

if "find_bird_last_click" not in st.session_state:
    st.session_state["find_bird_last_click"] = None

if "find_bird_map_revision" not in st.session_state:
    st.session_state["find_bird_map_revision"] = 0


# Page header
st.title("Find a Bird")

st.markdown("Discover where and when to look for your favourite bird species.")


# Load reference data
try:
    species = load_species()
    grids = load_grid_geometries()

except Exception as error:  # noqa: BLE001
    st.error("Could not load reference data.")
    st.exception(error)
    st.stop()

if species.empty:
    st.warning("No bird species available.")
    st.stop()

if grids.empty:
    st.warning("No reference grid available.")
    st.stop()


# Species and month filters
col1, col2 = st.columns(2)

with col1:
    species_key = select_species(species)

with col2:
    month = select_month()


# Load analytical data
try:
    metrics = load_find_bird_metrics(
        species_key=species_key,
        month=month,
    )

    coverage = load_observation_coverage()

    seasonal_metrics = load_find_bird_seasonal_pattern(
        species_key=species_key,
    )

except Exception as error:  # noqa: BLE001
    st.error("Could not load bird observation metrics.")
    st.exception(error)
    st.stop()


# Historical data coverage
if not coverage.empty:
    first_month = coverage["month_start"].min()
    last_month = coverage["month_start"].max()

    st.caption(
        f"Available observation data: "
        f"{first_month:%B %Y} – {last_month:%B %Y}"
        f" · {len(coverage)} months with observations"
    )

else:
    st.warning("No historical observation data available.")


# Observation summary
if metrics.empty:
    st.info("No observation data available for the selected species and month.")

else:
    render_find_bird_kpis(metrics)


st.divider()


# Spatial distribution
st.subheader("Where to look")

filter_col1, filter_col2 = st.columns(2)

with filter_col1:
    metric_column = st.selectbox(
        "Map metric",
        options=list(FIND_BIRD_METRICS),
        format_func=lambda value: FIND_BIRD_METRICS[value]["label"],
        key="find_bird_metric",
    )

with filter_col2:
    min_active_days = st.number_input(
        "Minimum active observation days",
        min_value=1,
        value=DEFAULT_MIN_ACTIVE_DAYS,
        step=1,
        key="find_bird_min_active_days",
        help=(
            "Minimum historical observation activity "
            "required for an area to be recommended."
        ),
    )

metric_config = FIND_BIRD_METRICS[metric_column]

st.caption(metric_config["description"])


# Filter eligible observation areas
eligible_metrics = metrics.loc[
    metrics["active_observation_days"] >= min_active_days
].copy()


# Rank observation areas
ranking = rank_observation_areas(
    metrics=metrics,
    grids=grids,
    min_active_days=min_active_days,
)


# Determine color scale
vmin = metric_config["vmin"]
vmax = metric_config["vmax"]

if vmax is None:
    vmax = calculate_color_scale_max(
        values=eligible_metrics[metric_column],
        percentage=metric_config["percentage"],
    )

    if not math.isfinite(vmax) or vmax <= vmin:
        vmax = vmin + 1.0


# Map and ranking layout
map_col, ranking_col = st.columns(
    [3, 2],
    gap="large",
)

with map_col:
    bird_map = create_base_map()

    add_choropleth_layer(
        map_object=bird_map,
        grids=grids,
        metrics=metrics,
        metric_column=metric_column,
        legend_title=metric_config["label"],
        vmin=vmin,
        vmax=vmax,
        percentage=metric_config["percentage"],
        min_active_days=min_active_days,
        tooltip_fields={
            "observation_count": "Observations:",
            "observation_days": "Species observation days:",
            "active_observation_days": "Active days:",
            "years_with_observations": "Active years:",
        },
    )

    add_selected_grid_layer(
        map_object=bird_map,
        grids=grids,
        grid_id=st.session_state["find_bird_selected_grid"],
    )

    add_ranked_area_markers(
        map_object=bird_map,
        ranking=ranking,
        top_n=TOP_N,
    )

    add_data_status_legend(
        map_object=bird_map,
        show_insufficient_activity=True,
    )

    fit_map_to_grids(
        map_object=bird_map,
        grids=grids,
    )

    st.caption("Click a grid cell to explore its local seasonal observation pattern.")

    map_result = st_folium(
        bird_map,
        height=MAP_HEIGHT,
        use_container_width=True,
        returned_objects=["last_clicked"],
        key=(f"find_bird_map_{st.session_state['find_bird_map_revision']}"),
    )

    # Process map interaction
    last_clicked = map_result.get("last_clicked")

    if last_clicked:
        click_coordinates = (
            last_clicked["lat"],
            last_clicked["lng"],
        )

        if click_coordinates != st.session_state["find_bird_last_click"]:
            st.session_state["find_bird_last_click"] = click_coordinates

            selected_grid_id = find_grid_at_location(
                grids=grids,
                latitude=click_coordinates[0],
                longitude=click_coordinates[1],
            )

            if (
                selected_grid_id is not None
                and selected_grid_id != st.session_state["find_bird_selected_grid"]
            ):
                st.session_state["find_bird_selected_grid"] = selected_grid_id

                st.rerun()

    if (
        metric_config["vmax"] is None
        and not eligible_metrics[metric_column].dropna().empty
    ):
        if metric_config["percentage"]:
            st.caption(
                f"Dynamic color scale: 0% – {vmax:.1%}. "
                "Based on the maximum value among eligible areas."
            )

        else:
            st.caption(
                f"Color scale capped at {vmax:,.2f} "
                "(95th percentile of positive values, minimum 1). "
                "Actual values are available in the tooltips."
            )

    st.caption(
        "Historical reporting patterns do not represent "
        "guaranteed sightings or population abundance."
    )


with ranking_col:
    render_top_observation_areas(
        ranking=ranking,
        top_n=TOP_N,
    )

    st.caption(f"{len(ranking):,} eligible areas with reported sightings.")

    st.caption(
        "Areas are ranked by detection frequency, "
        "regardless of the selected map metric."
    )


# Detailed ranking
with st.expander("View all observation areas"):
    if ranking.empty:
        st.info("No eligible observation areas.")

    else:
        st.dataframe(
            ranking[
                [
                    "rank",
                    "district_name",
                    "municipality_name",
                    "state_name",
                    "detection_frequency",
                    "observation_count",
                    "active_observation_days",
                    "mean_individual_count",
                    "years_with_observations",
                    "grid_id",
                ]
            ],
            column_config={
                "rank": "Rank",
                "district_name": "District",
                "municipality_name": "Main municipality",
                "state_name": "Federal state",
                "detection_frequency": (
                    st.column_config.NumberColumn(
                        "Detection frequency",
                        format="percent",
                    )
                ),
                "observation_count": "Observations",
                "active_observation_days": "Active days",
                "mean_individual_count": (
                    st.column_config.NumberColumn(
                        "Mean individuals",
                        format="%.1f",
                    )
                ),
                "years_with_observations": "Active years",
                "grid_id": "Grid ID",
            },
            hide_index=True,
            use_container_width=True,
        )

        st.caption(
            "Each row represents a 10 × 10 km grid cell. "
            "Administrative areas may appear multiple times."
        )


st.divider()


# Seasonal pattern
selected_grid_id = st.session_state["find_bird_selected_grid"]

if selected_grid_id is not None:
    st.subheader("Explore selected area")

    with st.container(border=True):
        render_selected_area(
            grids=grids,
            metrics=metrics,
            grid_id=selected_grid_id,
            min_active_days=min_active_days,
        )

        if st.button(
            "Clear area selection",
            key="find_bird_clear_selection",
        ):
            st.session_state["find_bird_selected_grid"] = None

            st.session_state["find_bird_last_click"] = None

            st.session_state["find_bird_map_revision"] += 1

            st.rerun()

        st.divider()

        local_metrics = load_local_seasonal_pattern(
            species_key=species_key,
            grid_id=selected_grid_id,
        )

        render_local_seasonal_pattern(
            local_metrics=local_metrics,
            national_metrics=seasonal_metrics,
            selected_month=month,
            min_active_days=min_active_days,
        )

    st.divider()


# Germany-wide seasonal pattern
render_seasonal_pattern(
    metrics=seasonal_metrics,
    selected_month=month,
)


# Data and methodology
with st.expander("About the data and methodology"):
    st.markdown("""
    **Data source**

    Historical bird occurrence records provided by GBIF.
    The application currently covers 12 selected bird species.

    **Historical data coverage**

    The displayed coverage describes months containing
    spatially assigned observation records. It does not
    guarantee complete ingestion or reporting.

    **Spatial resolution**

    Observations are aggregated into 10 × 10 km EEA grid
    cells. Administrative names describe the dominant
    administrative areas within each grid cell.

    **Detection frequency**

    For an individual grid cell, detection frequency is
    the proportion of active observation days on which
    the selected species was reported.

    Active observation days are days with at least one
    reported observation of any selected species within
    the respective grid cell.

    For the Germany-wide seasonal pattern, detection
    frequency is calculated across active grid-days.
    Grid cells with more active observation days therefore
    contribute more strongly to the overall metric.

    **Observation activity**

    The minimum activity filter excludes poorly documented
    areas from the ranking and metric-based map coloring.

    The observation summary and Germany-wide seasonal
    pattern are not affected by this filter.

    **Individual counts**

    Mean individual counts are calculated only from
    observations with valid individual count information.

    **Limitations**

    Observation records are influenced by reporting effort,
    accessibility, observer preferences and data availability.

    Detection frequency is not an estimate of encounter
    probability or population abundance.

    The absence of reported sightings does not demonstrate
    the absence of a species.

    **Local seasonal patterns**

    Selecting a grid cell displays its historical monthly
    detection frequency alongside the Germany-wide pattern.

    Local estimates may be less stable in areas with limited
    observation activity. Months below the selected minimum
    activity threshold are displayed with reduced opacity.

    The national pattern is weighted by active grid-days,
    whereas the local pattern is based on active days within
    the selected grid cell.
    """)
