"""Home page for the Birdwatching Explorer application."""

import streamlit as st
from services.database import get_connection

st.set_page_config(
    page_title="Birdwatching Explorer",
    page_icon="🐦",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_data(ttl=300)
def load_database_summary() -> dict:
    """Load descriptive statistics from the analytical database."""

    with get_connection() as con:
        result = con.execute("""
            SELECT
                COUNT(*) AS observation_count,
                COUNT(DISTINCT species_key) AS species_count,
                COUNT(DISTINCT grid_id) AS grid_count,
                MIN(observation_date) AS first_observation_date,
                MAX(observation_date) AS last_observation_date

            FROM main.fact_observation
        """).df()

    return result.iloc[0].to_dict()


st.title("🐦 Birdwatching Explorer Germany")

st.markdown(
    """
    Discover where and when to observe birds in Germany.

    Explore historical bird observations, seasonal patterns,
    regional species distributions and promising birdwatching
    locations.
    """
)

st.divider()

st.header("Explore birdlife")

col1, col2, col3 = st.columns(3)

with col1, st.container(border=True):
    st.subheader("Find a Bird")

    st.markdown(
        """
        Discover promising locations and seasons
        for a specific bird species.
        """
    )

    st.page_link(
        "pages/1_Find_a_Bird.py",
        label="Find a Bird",
        icon="🐦",
    )

with col2, st.container(border=True):
    st.subheader("Explore a Region")

    st.markdown(
        """
        Select a geographic area and discover which
        bird species are typically reported there.
        """
    )

    st.page_link(
        "pages/2_Explore_a_Region.py",
        label="Explore a Region",
        icon="🗺️",
    )

with col3, st.container(border=True):
    st.subheader("Hotspots")

    st.markdown(
        """
        Explore locations with high reported
        species richness and diversity.
        """
    )

    st.page_link(
        "pages/3_Hotspots.py",
        label="Discover Hotspots",
        icon="📍",
    )

st.divider()

st.header("About the data")

try:
    summary = load_database_summary()

except Exception as exc:  # noqa: BLE001
    st.error("The analytical database could not be loaded.")
    st.exception(exc)
    st.stop()

else:
    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Bird observations",
        f"{summary['observation_count']:,}",
    )

    col2.metric(
        "Observed species",
        summary["species_count"],
    )

    col3.metric(
        "Active grid cells",
        f"{summary['grid_count']:,}",
    )

    col4.metric(
        "Spatial resolution",
        "10 × 10 km",
    )

    st.caption(
        "Loaded observation period: "
        f"{summary['first_observation_date']} – "
        f"{summary['last_observation_date']}"
    )

st.divider()

st.header("Data sources and methodology")

st.markdown(
    """
    - **Bird observations:** Global Biodiversity Information
      Facility (GBIF)
    - **Spatial reference:** European Environment Agency
      (EEA) 10 × 10 km reference grid
    - **Weather data:** Open-Meteo Historical Weather API

    Historical observations are processed through an automated
    data pipeline and transformed into analytical datasets
    using DuckDB and dbt.
    """
)

st.info(
    """
    The application describes reported observations of selected
    bird species. The results do not represent actual population
    sizes, complete biodiversity or guaranteed probabilities
    of observing a bird.
    """,
    icon="ℹ️",
)
