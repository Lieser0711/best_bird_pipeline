"""Database queries for data monitoring."""

from datetime import date

import pandas as pd
import streamlit as st
from services.database import get_connection


@st.cache_data(ttl=300)
def load_monitoring_summary() -> pd.DataFrame:
    """Load general observation and data quality metrics."""

    query = """
        SELECT
            COUNT(*) AS total_observations,

            COUNT(DISTINCT species_key) AS observed_species,
            COUNT(DISTINCT observation_date) AS observation_days,
            COUNT(DISTINCT grid_id) AS active_grids,
            COUNT(DISTINCT dataset_key) AS data_providers,

            MIN(observation_date) AS first_observation_date,
            MAX(observation_date) AS last_observation_date,
            MAX(extracted_at) AS last_extraction_at,

            COUNT(grid_id) AS spatially_assigned_observations,

            COUNT(grid_id)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS spatial_assignment_rate,

            COUNT(individual_count)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS individual_count_coverage

        FROM main.fact_observation
    """

    with get_connection() as connection:
        return connection.execute(query).df()


@st.cache_data(ttl=300)
def load_monthly_coverage() -> pd.DataFrame:
    """Load monthly observation coverage."""

    query = """
        SELECT
            YEAR(observation_date) AS year,
            MONTH(observation_date) AS month,

            DATE_TRUNC(
                'month', observation_date
            )::DATE AS month_start,

            COUNT(*) AS observation_count,
            COUNT(DISTINCT observation_date) AS observation_days,
            COUNT(DISTINCT species_key) AS observed_species,
            COUNT(DISTINCT grid_id) AS active_grids,
            COUNT(DISTINCT dataset_key) AS data_providers,

            DAY(LAST_DAY(MIN(observation_date)))
                AS calendar_days,

            COUNT(DISTINCT observation_date)::DOUBLE
                / DAY(LAST_DAY(MIN(observation_date)))
                AS observation_day_coverage

        FROM main.fact_observation

        GROUP BY year, month, month_start
        ORDER BY year, month
    """

    with get_connection() as connection:
        return connection.execute(query).df()


@st.cache_data(ttl=300)
def load_species_monthly_coverage() -> pd.DataFrame:
    """Load monthly observation metrics for all species."""

    query = """
        SELECT
            f.species_key,
            s.common_name_de,
            s.scientific_name,

            YEAR(f.observation_date) AS year,
            MONTH(f.observation_date) AS month,

            DATE_TRUNC(
                'month', f.observation_date
            )::DATE AS month_start,

            COUNT(*) AS observation_count,
            COUNT(DISTINCT f.observation_date) AS observation_days,
            COUNT(DISTINCT f.grid_id) AS active_grids,
            COUNT(DISTINCT f.dataset_key) AS data_providers,

            COUNT(f.individual_count)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS individual_count_coverage

        FROM main.fact_observation AS f

        JOIN main.dim_species AS s
            ON f.species_key = s.species_key

        GROUP BY
            f.species_key,
            s.common_name_de,
            s.scientific_name,
            year,
            month,
            month_start

        ORDER BY
            s.common_name_de,
            year,
            month
    """

    with get_connection() as connection:
        return connection.execute(query).df()


@st.cache_data(ttl=300)
def load_annual_coverage() -> pd.DataFrame:
    """Load annual observation and data coverage metrics."""

    query = """
        SELECT
            YEAR(observation_date) AS year,

            COUNT(*) AS observation_count,
            COUNT(DISTINCT observation_date) AS observation_days,
            COUNT(DISTINCT species_key) AS observed_species,
            COUNT(DISTINCT grid_id) AS active_grids,
            COUNT(DISTINCT dataset_key) AS data_providers,

            COUNT(grid_id)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS spatial_assignment_rate,

            COUNT(individual_count)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS individual_count_coverage

        FROM main.fact_observation

        GROUP BY year
        ORDER BY year
    """

    with get_connection() as connection:
        return connection.execute(query).df()


@st.cache_data(ttl=300)
def load_species_annual_coverage() -> pd.DataFrame:
    """Load annual observation metrics by species."""

    query = """
        SELECT
            f.species_key,
            s.common_name_de,
            s.scientific_name,

            YEAR(f.observation_date) AS year,

            COUNT(*) AS observation_count,
            COUNT(DISTINCT f.observation_date) AS observation_days,
            COUNT(DISTINCT f.grid_id) AS active_grids,
            COUNT(DISTINCT f.dataset_key) AS data_providers,

            COUNT(f.individual_count)::DOUBLE
                / NULLIF(COUNT(*), 0)
                AS individual_count_coverage

        FROM main.fact_observation AS f

        JOIN main.dim_species AS s
            ON f.species_key = s.species_key

        GROUP BY
            f.species_key,
            s.common_name_de,
            s.scientific_name,
            year

        ORDER BY
            s.common_name_de,
            year
    """

    with get_connection() as connection:
        return connection.execute(query).df()


@st.cache_data(ttl=300)
def load_grid_activity(
    reference_start: date,
    reference_end: date,
    month: int,
) -> pd.DataFrame:
    """Load historical observation activity by grid cell."""

    query = """
        WITH activity AS (

            SELECT
                a.grid_id,

                COUNT(DISTINCT d.date)
                    AS active_observation_days,

                COUNT(DISTINCT d.year)
                    AS years_with_observations,

                SUM(a.total_observations)
                    AS total_observations

            FROM main.int_observation_activity_daily AS a

            JOIN main.dim_date AS d
                ON a.date_id = d.date_id

            WHERE d.date BETWEEN ? AND ?
                AND d.month = ?

            GROUP BY a.grid_id

        )

        SELECT
            g.grid_id,
            g.state_name,
            g.district_name,
            g.municipality_name,

            COALESCE(a.active_observation_days, 0)
                AS active_observation_days,

            COALESCE(a.years_with_observations, 0)
                AS years_with_observations,

            COALESCE(a.total_observations, 0)
                AS total_observations

        FROM main.dim_grid AS g

        LEFT JOIN activity AS a
            ON g.grid_id = a.grid_id

        ORDER BY g.grid_id
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [
                reference_start,
                reference_end,
                month,
            ],
        ).df()
