"""Regional species analytics and dynamic spatial aggregation."""

from collections.abc import Sequence
from datetime import date

import duckdb
import pandas as pd

REGIONAL_SPECIES_QUERY = """
WITH filtered AS (

    SELECT *

    FROM main.mart_region_species_daily

    WHERE grid_id IN (
        SELECT UNNEST(?::VARCHAR[])
    )

    AND iso_week = ?

    AND observation_date BETWEEN ? AND ?

),

species_metrics AS (

    SELECT
        species_key,

        SUM(observation_count)
            AS observation_count,

        COUNT(DISTINCT observation_date)
            AS observation_days,

        COUNT(DISTINCT iso_year)
            AS years_with_detections,

        SUM(individual_count_sum)
            AS individual_count_sum,

        SUM(individual_count_valid_n)
            AS individual_count_valid_n

    FROM filtered

    GROUP BY species_key

),

regional_activity AS (

    SELECT
        COUNT(DISTINCT observation_date)
            AS active_observation_days,

        COUNT(DISTINCT iso_year)
            AS years_with_observations,

        COALESCE(SUM(observation_count), 0)
            AS total_observations,

        COUNT(DISTINCT grid_id)
            AS active_grid_count

    FROM filtered

),

combined AS (

    SELECT
        species.species_key,
        species.scientific_name,
        species.common_name_de,

        COALESCE(metrics.observation_count, 0)
            AS observation_count,

        COALESCE(metrics.observation_days, 0)
            AS observation_days,

        COALESCE(metrics.years_with_detections, 0)
            AS years_with_detections,

        metrics.individual_count_sum,

        COALESCE(metrics.individual_count_valid_n, 0)
            AS individual_count_valid_n,

        activity.active_observation_days,
        activity.years_with_observations,
        activity.total_observations,
        activity.active_grid_count

    FROM main.dim_species AS species

    LEFT JOIN species_metrics AS metrics
        ON species.species_key = metrics.species_key

    CROSS JOIN regional_activity AS activity

)

SELECT
    *,

    observation_days
        / NULLIF(active_observation_days, 0)
        AS detection_frequency,

    individual_count_sum
        / NULLIF(individual_count_valid_n, 0)
        AS mean_individual_count,

    individual_count_valid_n
        / NULLIF(observation_count, 0)
        AS individual_count_coverage,

    observation_count
        / NULLIF(total_observations, 0)
        AS relative_observation_share

FROM combined

ORDER BY
    detection_frequency DESC NULLS LAST,
    observation_count DESC,
    species_key
"""

REGIONAL_COVERAGE_QUERY = """
WITH selected_grids AS (
    SELECT DISTINCT UNNEST(?::VARCHAR[]) AS grid_id
),

selected_dates AS (
    SELECT
        date_id,
        date AS observation_date,
        iso_year,
        iso_week
    FROM main.dim_date
    WHERE iso_week = ?
      AND date BETWEEN ? AND ?
),

grid_summary AS (
    SELECT
        COUNT(*) AS selected_grid_count
    FROM selected_grids
),

calendar_summary AS (
    SELECT
        COUNT(DISTINCT (iso_year, iso_week))
            AS historical_weeks,
        COUNT(*) AS possible_calendar_days
    FROM selected_dates
),

observation_summary AS (
    SELECT
        COUNT(DISTINCT (o.grid_id, o.date_id))
            AS active_grid_days,
        COUNT(DISTINCT o.date_id)
            AS active_observation_days,
        COUNT(DISTINCT o.grid_id)
            AS active_grid_count
    FROM main.mart_region_species_daily AS o
    INNER JOIN selected_grids AS g
        ON o.grid_id = g.grid_id
    INNER JOIN selected_dates AS d
        ON o.date_id = d.date_id
    WHERE o.observation_count > 0
)

SELECT
    g.selected_grid_count,
    c.historical_weeks,
    c.possible_calendar_days,

    g.selected_grid_count * c.possible_calendar_days
        AS possible_grid_days,

    o.active_grid_days,
    o.active_observation_days,
    o.active_grid_count,

    o.active_grid_days::DOUBLE
        / NULLIF(
            g.selected_grid_count * c.possible_calendar_days,
            0
        ) AS spatiotemporal_coverage

FROM grid_summary AS g
CROSS JOIN calendar_summary AS c
CROSS JOIN observation_summary AS o
"""


def validate_region_parameters(
    grid_ids: Sequence[str],
    iso_week: int,
    reference_start: date,
    reference_end: date,
) -> list[str]:
    """Validate and normalize regional query parameters."""

    if isinstance(grid_ids, str):
        msg = "Grid IDs must be a sequence of strings."
        raise TypeError(msg)

    if not grid_ids:
        msg = "At least one grid ID must be provided."
        raise ValueError(msg)

    if any(not isinstance(grid_id, str) or not grid_id.strip() for grid_id in grid_ids):
        msg = "Grid IDs must be non-empty strings."
        raise ValueError(msg)

    if not 1 <= iso_week <= 53:
        msg = "ISO week must be between 1 and 53."
        raise ValueError(msg)

    if reference_start > reference_end:
        msg = "Reference start must not be after reference end."
        raise ValueError(msg)

    return sorted(set(grid_ids))


def get_regional_species(
    connection: duckdb.DuckDBPyConnection,
    *,
    grid_ids: Sequence[str],
    iso_week: int,
    reference_start: date,
    reference_end: date,
) -> pd.DataFrame:
    """Calculate historical species metrics for a selected region.

    Detection frequency is based on distinct observation dates
    across all selected grid cells.

    All species from the species dimension are returned,
    including species without reported observations.
    """

    normalized_grid_ids = validate_region_parameters(
        grid_ids=grid_ids,
        iso_week=iso_week,
        reference_start=reference_start,
        reference_end=reference_end,
    )

    return connection.execute(
        REGIONAL_SPECIES_QUERY,
        [
            normalized_grid_ids,
            iso_week,
            reference_start,
            reference_end,
        ],
    ).df()


def get_regional_coverage(
    connection: duckdb.DuckDBPyConnection,
    *,
    grid_ids: Sequence[str],
    iso_week: int,
    reference_start: date,
    reference_end: date,
) -> pd.DataFrame:
    """Calculate spatiotemporal observation coverage for a region."""

    validated_grid_ids = validate_region_parameters(
        grid_ids=grid_ids,
        iso_week=iso_week,
        reference_start=reference_start,
        reference_end=reference_end,
    )

    return connection.execute(
        REGIONAL_COVERAGE_QUERY,
        [
            validated_grid_ids,
            iso_week,
            reference_start,
            reference_end,
        ],
    ).df()
