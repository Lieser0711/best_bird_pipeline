from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

logger = logging.getLogger(__name__)


class DuckDBStorage:
    """Read analytical data from DuckDB."""

    def __init__(
        self,
        database_path: Path,
    ) -> None:

        self.database_path = database_path

    def get_weather_target_grids(
        self,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        """Return grid cells with observations in a period."""

        if start_date > end_date:
            raise ValueError("Start date must not exceed end date.")

        query = """
            SELECT
                grid.grid_id,
                grid.centroid_latitude,
                grid.centroid_longitude,

                SUM(activity.total_observations)
                    AS total_observations

            FROM main.int_observation_activity_daily AS activity

            INNER JOIN main.dim_grid AS grid
                ON activity.grid_id = grid.grid_id

            INNER JOIN main.dim_date AS dates
                ON activity.date_id = dates.date_id

            WHERE dates.date BETWEEN ? AND ?

            GROUP BY
                grid.grid_id,
                grid.centroid_latitude,
                grid.centroid_longitude

            ORDER BY grid.grid_id
        """

        with duckdb.connect(
            str(self.database_path),
            read_only=True,
        ) as connection:
            dataframe = connection.execute(
                query,
                [start_date, end_date],
            ).df()

        logger.info(
            "Found %s weather target grids for %s to %s",
            len(dataframe),
            start_date,
            end_date,
        )

        return dataframe


class LimitedGridProvider:
    """Limit the number of grids for test runs."""

    def __init__(
        self,
        storage: DuckDBStorage,
        limit: int,
    ) -> None:

        if limit < 1:
            raise ValueError("Grid limit must be positive.")

        self.storage = storage
        self.limit = limit

    def get_weather_target_grids(
        self,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:

        dataframe = self.storage.get_weather_target_grids(
            start_date=start_date,
            end_date=end_date,
        )

        return dataframe.head(self.limit).copy()
