"""Read-only DuckDB connections for the Streamlit application."""

from collections.abc import Iterator
from contextlib import contextmanager

import duckdb
import geopandas as gpd
import streamlit as st

from best_bird_pipeline.config import get_settings


@contextmanager
def get_connection() -> Iterator[duckdb.DuckDBPyConnection]:
    """Provide a read-only connection to the analytical database."""

    settings = get_settings()
    database_path = settings.duckdb_path

    if not database_path.is_file():
        msg = f"Analytical database not found: {database_path}"
        raise FileNotFoundError(msg)

    with duckdb.connect(
        str(database_path),
        read_only=True,
    ) as connection:
        yield connection


@st.cache_data(ttl=3600)
def load_grid_geometries() -> gpd.GeoDataFrame:
    """Load EEA grid geometries and administrative attributes."""

    with get_connection() as connection:
        connection.execute("LOAD spatial")

        grids = connection.execute("""
            SELECT
                grid_id,
                centroid_latitude,
                centroid_longitude,
                area_km2,

                state_code,
                state_name,

                district_code,
                district_name,
                district_type,
                district_overlap_share,

                municipality_code,
                municipality_name,
                municipality_type,
                municipality_overlap_share,

                ST_AsWKB(
                    ST_Transform(
                        geometry,
                        'EPSG:3035',
                        'EPSG:4326',
                        always_xy := TRUE
                    )
                ) AS geometry_wkb

            FROM main.dim_grid

            ORDER BY grid_id
        """).df()

    geometry = gpd.GeoSeries.from_wkb(
        grids.pop("geometry_wkb").map(bytes),
        crs="EPSG:4326",
    )

    return gpd.GeoDataFrame(
        grids,
        geometry=geometry,
        crs="EPSG:4326",
    )
