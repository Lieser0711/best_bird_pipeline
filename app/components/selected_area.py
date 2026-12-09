"""Display information about a selected observation area."""

import geopandas as gpd
import pandas as pd
import streamlit as st


def render_selected_area(
    grids: gpd.GeoDataFrame,
    metrics: pd.DataFrame,
    grid_id: str,
    min_active_days: int,
) -> None:
    """Render metadata and metrics for a selected grid cell."""

    selected_grid = grids.loc[grids["grid_id"] == grid_id]

    if selected_grid.empty:
        return

    grid = selected_grid.iloc[0]

    municipality = grid["municipality_name"]
    district = grid["district_name"]
    state = grid["state_name"]

    area_name = municipality if pd.notna(municipality) else grid_id

    location_parts = [str(value) for value in [district, state] if pd.notna(value)]

    st.markdown(f"**{area_name}**")

    if location_parts:
        st.caption(" · ".join(location_parts))

    st.caption(f"Grid ID: {grid_id} · 10 × 10 km")

    selected_metrics = metrics.loc[metrics["grid_id"] == grid_id]

    if selected_metrics.empty:
        st.info("No observation data available for this area in the selected month.")
        return

    row = selected_metrics.iloc[0]

    detection_frequency = row["detection_frequency"]

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Detection frequency",
        (f"{detection_frequency:.1%}" if pd.notna(detection_frequency) else "—"),
    )

    col2.metric(
        "Reported observations",
        f"{int(row['observation_count']):,}",
    )

    col3.metric(
        "Active days",
        f"{int(row['active_observation_days']):,}",
    )

    if row["active_observation_days"] < min_active_days:
        st.warning(
            "This area does not meet the minimum observation activity requirement."
        )
