"""Explore historical bird observations in a selected region."""

from datetime import date

import streamlit as st
from components.filters import select_calendar_week
from components.kpis import render_regional_coverage_kpis
from components.region_selection import render_region_selection
from components.tables import (
    render_regional_species_overview,
    render_regional_species_table,
)
from services.database import load_grid_geometries
from services.queries import (
    load_regional_coverage,
    load_regional_species,
)

REFERENCE_START = date(2021, 1, 1)
REFERENCE_END = date(2025, 12, 31)


st.set_page_config(
    page_title="Explore a Region",
    page_icon="🗺️",
    layout="wide",
)

st.title("Explore a Region")

st.markdown(
    "Discover which bird species have historically "
    "been observed in your selected region."
)

st.caption(f"Historical reference period: {REFERENCE_START.year}–{REFERENCE_END.year}")


# Load reference grid
try:
    grids = load_grid_geometries()

except Exception as error:  # noqa: BLE001
    st.error(f"Could not load grid geometries: {error}")
    st.stop()


# Temporal selection
date_column, _ = st.columns([1, 2])

with date_column:
    iso_week = select_calendar_week()


st.divider()


# Reserve space for observation coverage
coverage_container = st.container()

st.divider()


# Main dashboard layout
map_column, results_column = st.columns(
    [3, 2],
    gap="large",
)


# Spatial selection
with map_column:
    selected_grids = render_region_selection(grids)


# Initial state without a selected region
if selected_grids.empty:
    with coverage_container:
        st.subheader("Observation coverage")
        st.info(
            "Select a region on the map to explore "
            "the available historical observation data."
        )

    with results_column:
        st.subheader("Birds in this region")
        st.info(
            "Draw a rectangle or polygon on the map "
            "to discover historically reported bird species."
        )

    st.stop()


grid_ids = tuple(sorted(selected_grids["grid_id"].astype(str).unique()))


# Regional analytics
try:
    with st.spinner("Analyzing regional observations..."):
        regional_coverage = load_regional_coverage(
            grid_ids=grid_ids,
            iso_week=iso_week,
            reference_start=REFERENCE_START,
            reference_end=REFERENCE_END,
        )

        regional_species = load_regional_species(
            grid_ids=grid_ids,
            iso_week=iso_week,
            reference_start=REFERENCE_START,
            reference_end=REFERENCE_END,
        )

except Exception as error:  # noqa: BLE001
    st.error(f"Could not load regional metrics: {error}")
    st.stop()


# Observation coverage above the map
with coverage_container:
    render_regional_coverage_kpis(regional_coverage)


# Species overview next to the map
with results_column:
    render_regional_species_overview(regional_species)


st.divider()


# Detailed observation data
with st.expander("Detailed observation data"):
    render_regional_species_table(regional_species)


# Administrative and spatial details
with st.expander("Selected grid details"):
    col1, col2 = st.columns(2)

    col1.metric(
        "Grid area",
        f"{selected_grids['area_km2'].sum():,.0f} km²",
        help=(
            "Combined area of the selected grid cells, "
            "not the exact area of the drawn region."
        ),
    )

    col2.metric(
        "Federal states",
        selected_grids["state_name"].nunique(),
    )

    st.dataframe(
        selected_grids[
            [
                "grid_id",
                "state_name",
                "district_name",
                "municipality_name",
                "area_km2",
            ]
        ],
        hide_index=True,
        use_container_width=True,
    )


# Methodology
with st.expander("About the metrics"):
    st.markdown(
        """
        **Detection frequency**

        Percentage of active calendar days on which
        a species was reported at least once within
        the selected region.

        **Mean individuals per report**

        Average number of individuals across observation
        reports with a valid individual count.

        **Spatiotemporal data coverage**

        Percentage of possible grid-days with at least
        one observation report of any of the 12 selected
        bird species.

        **Historical reference period**

        Observations from the corresponding ISO calendar
        week across the historical reference period.

        Regional metrics include the full selected grid
        cells rather than the exact drawn polygon.

        Historical observation patterns are not direct
        estimates of the probability of seeing a species.
        """
    )
