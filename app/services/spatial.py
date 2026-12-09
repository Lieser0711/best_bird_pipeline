"""Spatial selection utilities for the dashboard."""

import geopandas as gpd
from shapely.geometry import Point, shape


def find_grid_at_location(
    grids: gpd.GeoDataFrame,
    latitude: float,
    longitude: float,
) -> str | None:
    """Return the grid ID covering the selected location."""

    if grids.empty:
        return None

    point = (
        gpd.GeoSeries(
            [Point(longitude, latitude)],
            crs="EPSG:4326",
        )
        .to_crs(grids.crs)
        .iloc[0]
    )

    matches = grids.loc[
        grids.geometry.covers(point),
        "grid_id",
    ]

    if matches.empty:
        return None

    return str(matches.sort_values().iloc[0])


def select_grids_by_geometry(
    grids: gpd.GeoDataFrame,
    selection: dict,
) -> gpd.GeoDataFrame:
    """Select grid cells overlapping a drawn region."""

    if grids.empty:
        return grids.copy()

    if grids.crs is None:
        raise ValueError("Grid CRS must be defined.")

    geometry = shape(selection["geometry"])

    if geometry.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Selection must be a polygon.")

    if geometry.is_empty or not geometry.is_valid:
        raise ValueError("Invalid selection geometry.")

    selection_geometry = (
        gpd.GeoSeries(
            [geometry],
            crs="EPSG:4326",
        )
        .to_crs("EPSG:3035")
        .iloc[0]
    )

    projected_grids = grids.to_crs("EPSG:3035")

    candidates = projected_grids.geometry.intersects(selection_geometry)

    overlap_area = (
        projected_grids.loc[candidates].geometry.intersection(selection_geometry).area
    )

    selected_indices = overlap_area.loc[overlap_area.gt(0)].index

    return grids.loc[selected_indices].copy()
