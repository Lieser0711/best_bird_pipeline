from collections.abc import Iterator
from datetime import date

import duckdb
import pandas as pd
import pytest

from best_bird_pipeline.analytics.region import (
    get_regional_species,
    validate_region_parameters,
)

REFERENCE_START = date(2021, 1, 1)
REFERENCE_END = date(2025, 12, 31)


@pytest.fixture
def connection() -> Iterator[duckdb.DuckDBPyConnection]:
    """Create an isolated database with synthetic observations."""

    with duckdb.connect(":memory:") as con:
        con.execute("""
            CREATE TABLE dim_species (
                species_key BIGINT PRIMARY KEY,
                scientific_name VARCHAR,
                common_name_de VARCHAR
            )
        """)

        con.execute("""
            INSERT INTO dim_species VALUES
                (1, 'Turdus merula', 'Amsel'),
                (2, 'Parus major', 'Kohlmeise'),
                (3, 'Merops apiaster', 'Bienenfresser')
        """)

        con.execute("""
            CREATE TABLE mart_region_species_daily (
                species_key BIGINT,
                grid_id VARCHAR,
                observation_date DATE,
                iso_year INTEGER,
                iso_week INTEGER,
                observation_count BIGINT,
                individual_count_sum BIGINT,
                individual_count_valid_n BIGINT
            )
        """)

        con.execute("""
            INSERT INTO mart_region_species_daily VALUES
                (1, 'A', '2023-06-12', 2023, 24, 2, 5, 2),
                (1, 'B', '2023-06-12', 2023, 24, 3, 6, 3),
                (2, 'A', '2023-06-12', 2023, 24, 1, 2, 1),
                (2, 'A', '2023-06-13', 2023, 24, 2, NULL, 0),
                (1, 'B', '2023-06-14', 2023, 24, 1, NULL, 0),
                (2, 'A', '2024-06-10', 2024, 24, 3, 9, 3),
                (1, 'C', '2023-06-15', 2023, 24, 100, 200, 100),
                (1, 'A', '2023-06-19', 2023, 25, 100, 200, 100),
                (1, 'A', '2020-06-08', 2020, 24, 100, 200, 100)
        """)

        yield con


@pytest.fixture
def regional_result(
    connection: duckdb.DuckDBPyConnection,
) -> pd.DataFrame:
    """Return metrics for the default test region."""

    return get_regional_species(
        connection=connection,
        grid_ids=["A", "B"],
        iso_week=24,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    ).set_index("species_key")


def test_returns_all_species(
    regional_result: pd.DataFrame,
) -> None:
    assert len(regional_result) == 3
    assert regional_result.index.is_unique
    assert set(regional_result.index) == {1, 2, 3}


def test_overlapping_observation_days(
    regional_result: pd.DataFrame,
) -> None:
    blackbird = regional_result.loc[1]

    assert blackbird["observation_count"] == 6
    assert blackbird["observation_days"] == 2
    assert blackbird["active_observation_days"] == 4

    assert blackbird["detection_frequency"] == pytest.approx(0.5)


def test_historical_aggregation(
    regional_result: pd.DataFrame,
) -> None:
    great_tit = regional_result.loc[2]

    assert great_tit["observation_days"] == 3
    assert great_tit["active_observation_days"] == 4
    assert great_tit["years_with_detections"] == 2
    assert great_tit["years_with_observations"] == 2

    assert great_tit["detection_frequency"] == pytest.approx(0.75)


def test_spatial_and_temporal_filtering(
    regional_result: pd.DataFrame,
) -> None:
    assert regional_result["observation_count"].sum() == 12

    assert (regional_result["total_observations"] == 12).all()

    assert (regional_result["active_grid_count"] == 2).all()


def test_weighted_mean_individual_count(
    regional_result: pd.DataFrame,
) -> None:
    blackbird = regional_result.loc[1]

    assert blackbird["individual_count_sum"] == 11
    assert blackbird["individual_count_valid_n"] == 5

    assert blackbird["mean_individual_count"] == pytest.approx(11 / 5)

    assert blackbird["individual_count_coverage"] == pytest.approx(5 / 6)


def test_species_without_detections(
    regional_result: pd.DataFrame,
) -> None:
    bee_eater = regional_result.loc[3]

    assert bee_eater["observation_count"] == 0
    assert bee_eater["observation_days"] == 0
    assert bee_eater["years_with_detections"] == 0
    assert bee_eater["detection_frequency"] == 0
    assert bee_eater["relative_observation_share"] == 0

    assert pd.isna(bee_eater["individual_count_sum"])
    assert pd.isna(bee_eater["mean_individual_count"])
    assert pd.isna(bee_eater["individual_count_coverage"])


def test_region_without_observations(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    result = get_regional_species(
        connection=connection,
        grid_ids=["A", "B"],
        iso_week=30,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    )

    assert len(result) == 3
    assert (result["observation_count"] == 0).all()
    assert (result["active_observation_days"] == 0).all()
    assert (result["active_grid_count"] == 0).all()

    assert result["detection_frequency"].isna().all()
    assert result["relative_observation_share"].isna().all()
    assert result["mean_individual_count"].isna().all()


def test_relative_observation_share(
    regional_result: pd.DataFrame,
) -> None:
    assert regional_result.loc[1, "relative_observation_share"] == pytest.approx(0.5)

    assert regional_result.loc[2, "relative_observation_share"] == pytest.approx(0.5)

    assert regional_result["relative_observation_share"].sum() == pytest.approx(1.0)


def test_duplicate_grid_ids(
    connection: duckdb.DuckDBPyConnection,
    regional_result: pd.DataFrame,
) -> None:
    result = get_regional_species(
        connection=connection,
        grid_ids=["A", "B", "A", "B"],
        iso_week=24,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    ).set_index("species_key")

    pd.testing.assert_frame_equal(
        result,
        regional_result,
    )


def test_single_grid(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    result = get_regional_species(
        connection=connection,
        grid_ids=["A"],
        iso_week=24,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    ).set_index("species_key")

    blackbird = result.loc[1]

    assert blackbird["observation_count"] == 2
    assert blackbird["observation_days"] == 1
    assert blackbird["active_observation_days"] == 3

    assert blackbird["detection_frequency"] == pytest.approx(1 / 3)


def test_all_individual_counts_missing(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    connection.execute("""
        UPDATE mart_region_species_daily
        SET
            individual_count_sum = NULL,
            individual_count_valid_n = 0
        WHERE species_key = 1
    """)

    result = get_regional_species(
        connection=connection,
        grid_ids=["A", "B"],
        iso_week=24,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    ).set_index("species_key")

    blackbird = result.loc[1]

    assert blackbird["observation_count"] == 6
    assert blackbird["individual_count_valid_n"] == 0
    assert blackbird["individual_count_coverage"] == 0

    assert pd.isna(blackbird["individual_count_sum"])
    assert pd.isna(blackbird["mean_individual_count"])


@pytest.mark.parametrize("iso_week", [-1, 0, 54])
def test_invalid_iso_week(iso_week: int) -> None:
    with pytest.raises(ValueError, match="ISO week"):
        validate_region_parameters(
            grid_ids=["A"],
            iso_week=iso_week,
            reference_start=REFERENCE_START,
            reference_end=REFERENCE_END,
        )


@pytest.mark.parametrize("grid_ids", [[], [""], [" "]])
def test_invalid_grid_ids(grid_ids: list[str]) -> None:
    with pytest.raises(ValueError, match="[Gg]rid ID"):
        validate_region_parameters(
            grid_ids=grid_ids,
            iso_week=24,
            reference_start=REFERENCE_START,
            reference_end=REFERENCE_END,
        )


def test_reversed_reference_period() -> None:
    with pytest.raises(ValueError, match="Reference start"):
        validate_region_parameters(
            grid_ids=["A"],
            iso_week=24,
            reference_start=REFERENCE_END,
            reference_end=REFERENCE_START,
        )


def test_grid_ids_normalization() -> None:
    result = validate_region_parameters(
        grid_ids=["B", "A", "B"],
        iso_week=24,
        reference_start=REFERENCE_START,
        reference_end=REFERENCE_END,
    )

    assert result == ["A", "B"]


def test_grid_ids_as_string() -> None:
    with pytest.raises(TypeError, match="sequence"):
        validate_region_parameters(
            grid_ids="ABC",
            iso_week=24,
            reference_start=REFERENCE_START,
            reference_end=REFERENCE_END,
        )
