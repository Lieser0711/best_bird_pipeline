"""Database queries for data quality monitoring."""

import pandas as pd
import streamlit as st
from services.database import get_connection


@st.cache_data(ttl=300)
def load_fact_quality(
    year: int | None = None,
) -> pd.DataFrame:
    """Load quality indicators for analytical observations."""

    query = """
        SELECT
            COUNT(*) AS total_observations,

            COUNT(DISTINCT gbif_id)
                AS unique_observations,

            COUNT(*) - COUNT(DISTINCT gbif_id)
                AS duplicate_records,

            COUNT(grid_id)
                AS spatially_assigned,

            COUNT(*) - COUNT(grid_id)
                AS spatially_unassigned,

            COUNT(grid_id)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS spatial_assignment_rate,

            COUNT(individual_count)
                AS valid_individual_counts,

            COUNT(*) - COUNT(individual_count)
                AS missing_individual_counts,

            COUNT(individual_count)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS individual_count_coverage,

            COUNT(*) FILTER (
                WHERE has_invalid_individual_count
            ) AS invalid_individual_counts,

            COUNT(coordinate_uncertainty_m)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS coordinate_uncertainty_coverage,

            MEDIAN(coordinate_uncertainty_m)
                AS median_coordinate_uncertainty,

            QUANTILE_CONT(
                coordinate_uncertainty_m, 0.95
            ) AS p95_coordinate_uncertainty

        FROM main.fact_observation

        WHERE (
            ? IS NULL
            OR YEAR(observation_date) = ?
        )
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [year, year],
        ).df()


@st.cache_data(ttl=300)
def load_monthly_quality(
    year: int | None = None,
) -> pd.DataFrame:
    """Load monthly analytical data quality metrics."""

    query = """
        SELECT
            DATE_TRUNC(
                'month', observation_date
            )::DATE AS month_start,

            COUNT(*) AS observation_count,

            COUNT(grid_id)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS spatial_assignment_rate,

            COUNT(individual_count)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS individual_count_coverage,

            COUNT(coordinate_uncertainty_m)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS coordinate_uncertainty_coverage,

            MEDIAN(coordinate_uncertainty_m)
                AS median_coordinate_uncertainty,

            COUNT(*) FILTER (
                WHERE has_invalid_individual_count
            ) AS invalid_individual_counts

        FROM main.fact_observation

        WHERE (
            ? IS NULL
            OR YEAR(observation_date) = ?
        )

        GROUP BY month_start
        ORDER BY month_start
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [year, year],
        ).df()


@st.cache_data(ttl=300)
def load_species_quality(
    year: int | None = None,
) -> pd.DataFrame:
    """Load analytical quality metrics by species."""

    query = """
        SELECT
            s.species_key,
            s.common_name_de,
            s.scientific_name,

            COUNT(*) AS observation_count,

            COUNT(grid_id)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS spatial_assignment_rate,

            COUNT(individual_count)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS individual_count_coverage,

            COUNT(coordinate_uncertainty_m)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS coordinate_uncertainty_coverage,

            COUNT(*) FILTER (
                WHERE has_invalid_individual_count
            ) AS invalid_individual_counts,

            MEDIAN(coordinate_uncertainty_m)
                AS median_coordinate_uncertainty

        FROM main.fact_observation AS f

        JOIN main.dim_species AS s
            ON f.species_key = s.species_key

        WHERE (
            ? IS NULL
            OR YEAR(f.observation_date) = ?
        )

        GROUP BY
            s.species_key,
            s.common_name_de,
            s.scientific_name

        ORDER BY s.common_name_de
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [year, year],
        ).df()


@st.cache_data(ttl=300)
def load_provider_quality(
    year: int | None = None,
) -> pd.DataFrame:
    """Load analytical quality metrics by GBIF dataset."""

    query = """
        SELECT
            COALESCE(
                dataset_key,
                'Unknown dataset'
            ) AS dataset_key,

            COUNT(*) AS observation_count,

            COUNT(grid_id)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS spatial_assignment_rate,

            COUNT(individual_count)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS individual_count_coverage,

            COUNT(coordinate_uncertainty_m)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS coordinate_uncertainty_coverage,

            MEDIAN(coordinate_uncertainty_m)
                AS median_coordinate_uncertainty,

            COUNT(*) FILTER (
                WHERE has_invalid_individual_count
            ) AS invalid_individual_counts

        FROM main.fact_observation

        WHERE (
            ? IS NULL
            OR YEAR(observation_date) = ?
        )

        GROUP BY 1
        ORDER BY observation_count DESC
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [year, year],
        ).df()


@st.cache_data(ttl=300)
def load_grid_assignment_quality(
    year: int | None = None,
) -> pd.DataFrame:
    """Load spatial assignment outcomes."""

    query = """
        SELECT
            grid_assignment_status,

            COUNT(*) AS observation_count,

            COUNT(*)::DOUBLE
                / SUM(COUNT(*)) OVER ()
                AS observation_share

        FROM main.fact_observation

        WHERE (
            ? IS NULL
            OR YEAR(observation_date) = ?
        )

        GROUP BY grid_assignment_status
        ORDER BY observation_count DESC
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [year, year],
        ).df()
