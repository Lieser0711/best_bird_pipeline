from datetime import date

import duckdb
import pytest

from best_bird_pipeline.storage.duckdb import (
    DuckDBStorage,
    LimitedGridProvider,
)


@pytest.fixture
def database_path(tmp_path):

    path = tmp_path / "test.duckdb"

    with duckdb.connect(str(path)) as con:
        con.execute("""
            CREATE TABLE dim_grid (
                grid_id VARCHAR,
                centroid_latitude DOUBLE,
                centroid_longitude DOUBLE
            );

            INSERT INTO dim_grid VALUES
                ('Grid_A', 53.55, 10.0),
                ('Grid_B', 52.52, 13.4),
                ('Grid_C', 48.13, 11.58);

            CREATE TABLE dim_date (
                date_id INTEGER,
                date DATE
            );

            INSERT INTO dim_date VALUES
                (20250601, '2025-06-01'),
                (20250602, '2025-06-02'),
                (20250701, '2025-07-01');

            CREATE TABLE int_observation_activity_daily (
                grid_id VARCHAR,
                date_id INTEGER,
                total_observations INTEGER
            );

            INSERT INTO int_observation_activity_daily VALUES
                ('Grid_A', 20250601, 5),
                ('Grid_A', 20250602, 3),
                ('Grid_B', 20250601, 2),
                ('Grid_C', 20250701, 10);
        """)

    return path


def test_get_weather_target_grids(database_path):

    storage = DuckDBStorage(database_path)

    result = storage.get_weather_target_grids(
        date(2025, 6, 1),
        date(2025, 6, 30),
    )

    assert result["grid_id"].tolist() == [
        "Grid_A",
        "Grid_B",
    ]

    assert result["total_observations"].tolist() == [
        8,
        2,
    ]


def test_grid_coordinates(database_path):

    storage = DuckDBStorage(database_path)

    result = storage.get_weather_target_grids(
        date(2025, 6, 1),
        date(2025, 6, 30),
    )

    assert result.iloc[0]["centroid_latitude"] == 53.55

    assert result.iloc[0]["centroid_longitude"] == 10.0


def test_empty_period(database_path):

    storage = DuckDBStorage(database_path)

    result = storage.get_weather_target_grids(
        date(2025, 8, 1),
        date(2025, 8, 31),
    )

    assert result.empty


def test_invalid_date_range(database_path):

    storage = DuckDBStorage(database_path)

    with pytest.raises(ValueError):
        storage.get_weather_target_grids(
            date(2025, 6, 30),
            date(2025, 6, 1),
        )


def test_limited_grid_provider(database_path):

    storage = DuckDBStorage(database_path)

    provider = LimitedGridProvider(
        storage=storage,
        limit=1,
    )

    result = provider.get_weather_target_grids(
        date(2025, 6, 1),
        date(2025, 6, 30),
    )

    assert len(result) == 1

    assert result.iloc[0]["grid_id"] == "Grid_A"


def test_invalid_grid_limit(database_path):

    storage = DuckDBStorage(database_path)

    with pytest.raises(ValueError):
        LimitedGridProvider(
            storage=storage,
            limit=0,
        )
