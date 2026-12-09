"""Interactive map-based region selection."""

import geopandas as gpd
import streamlit as st
from components.maps import (
    add_grid_layer,
    create_base_map,
)
from folium.plugins import Draw
from services.spatial import select_grids_by_geometry
from streamlit_folium import st_folium


def render_region_selection(
    grids: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    """Render a map and return the selected grid cells."""

    st.subheader("Select a region")

    st.caption(
        "Draw a rectangle or polygon on the map to select your observation region."
    )

    map_object = create_base_map()

    add_grid_layer(
        map_object,
        grids,
    )

    Draw(
        export=False,
        draw_options={
            "polyline": False,
            "rectangle": {
                "shapeOptions": {
                    "color": "#245B38",
                    "weight": 2,
                    "fillOpacity": 0.15,
                }
            },
            "polygon": {
                "allowIntersection": False,
                "shapeOptions": {
                    "color": "#245B38",
                    "weight": 2,
                    "fillOpacity": 0.15,
                },
            },
            "circle": False,
            "circlemarker": False,
            "marker": False,
        },
        edit_options={
            "edit": False,
            "remove": True,
        },
    ).add_to(map_object)

    map_result = st_folium(
        map_object,
        height=600,
        use_container_width=True,
        returned_objects=["all_drawings"],
        key="explore_region_map",
    )

    drawings = map_result.get("all_drawings") or []

    if not drawings:
        return grids.iloc[0:0].copy()

    selection = drawings[-1]

    return select_grids_by_geometry(
        grids,
        selection,
    )
