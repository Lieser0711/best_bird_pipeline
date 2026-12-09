"""Analytical database queries for the Streamlit application."""

from datetime import date

import pandas as pd
import streamlit as st
from services.database import get_connection

from best_bird_pipeline.analytics.region import (
    get_regional_coverage,
    get_regional_species,
)


@st.cache_data(ttl=3600)
def load_species() -> pd.DataFrame:
    """Load available bird species."""

    with get_connection() as connection:
        return connection.execute("""
            SELECT
                species_key,
                scientific_name,
                common_name_de
            FROM main.dim_species
            ORDER BY common_name_de
        """).df()


@st.cache_data(ttl=3600)
def load_find_bird_metrics(
    species_key: int,
    month: int,
) -> pd.DataFrame:
    """Load seasonal metrics for a selected species and month."""

    with get_connection() as connection:
        return connection.execute(
            """
            SELECT
                grid_id,
                species_key,
                common_name_de,
                month,
                reference_start_date,
                reference_end_date,
                reference_years,
                years_with_observations,
                years_with_detections,
                observation_count,
                observation_days,
                active_observation_days,
                detection_frequency,
                mean_individual_count,
                individual_count_sum,
                individual_count_valid_n,
                individual_count_coverage,
                relative_observation_share
            FROM main.mart_find_bird_seasonal
            WHERE species_key = ?
                AND month = ?
            ORDER BY grid_id
            """,
            [species_key, month],
        ).df()


@st.cache_data(ttl=3600)
def load_find_bird_seasonal_pattern(
    species_key: int,
) -> pd.DataFrame:
    """Load aggregated monthly metrics for a selected species."""

    with get_connection() as connection:
        return connection.execute(
            """
            SELECT
                month,

                SUM(observation_count)
                    AS observation_count,

                SUM(observation_days)
                    AS species_grid_days,

                SUM(active_observation_days)
                    AS active_grid_days,

                SUM(observation_days)::DOUBLE
                    / NULLIF(SUM(active_observation_days), 0)
                    AS detection_frequency,

                SUM(individual_count_sum)
                    AS individual_count_sum,

                SUM(individual_count_valid_n)
                    AS individual_count_valid_n,

                SUM(individual_count_sum)::DOUBLE
                    / NULLIF(SUM(individual_count_valid_n), 0)
                    AS mean_individual_count,

                SUM(individual_count_valid_n)::DOUBLE
                    / NULLIF(SUM(observation_count), 0)
                    AS individual_count_coverage,

                SUM(observation_count)::DOUBLE
                    / NULLIF(SUM(total_observations), 0)
                    AS relative_observation_share,

                COUNT(*) FILTER (
                    WHERE observation_count > 0
                ) AS grids_with_detections,

                COUNT(*) AS active_grids

            FROM main.mart_find_bird_seasonal

            WHERE species_key = ?

            GROUP BY month

            ORDER BY month
            """,
            [species_key],
        ).df()


@st.cache_data(ttl=3600)
def load_observation_coverage() -> pd.DataFrame:
    """Load monthly observation data coverage."""

    with get_connection() as connection:
        return connection.execute("""
            SELECT
                DATE_TRUNC('month', observation_date)::DATE
                    AS month_start,

                COUNT(DISTINCT observation_date)
                    AS observation_days,

                COUNT(*) AS observation_count,

                COUNT(DISTINCT grid_id)
                    AS active_grids

            FROM main.fact_observation

            WHERE grid_id IS NOT NULL

            GROUP BY month_start

            ORDER BY month_start
        """).df()


@st.cache_data(ttl=3600)
def load_local_seasonal_pattern(
    species_key: int,
    grid_id: str,
) -> pd.DataFrame:
    """Load seasonal observation metrics for a selected grid cell."""

    query = """
        SELECT
            month,
            month_name,
            observation_count,
            observation_days,
            active_observation_days,
            detection_frequency,
            mean_individual_count,
            individual_count_coverage,
            relative_observation_share,
            years_with_observations,
            years_with_detections

        FROM main.mart_find_bird_seasonal

        WHERE species_key = ?
            AND grid_id = ?

        ORDER BY month
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [species_key, grid_id],
        ).df()


@st.cache_data(ttl=3600)
def load_hotspot_metrics(month: int) -> pd.DataFrame:
    """Load historical hotspot metrics for a selected calendar month."""

    query = """
        SELECT
            grid_id,
            centroid_latitude,
            centroid_longitude,
            month,
            month_name,

            reference_start_date,
            reference_end_date,
            reference_years,
            years_with_observations,

            unique_species,
            avg_daily_species_richness,
            max_daily_species_richness,
            daily_species_richness_sum,

            shannon_diversity,
            species_evenness,

            total_observations,
            active_observation_days,
            mean_daily_observations,

            total_individual_count_sum,
            total_individual_count_valid_n,
            individual_count_coverage

        FROM main.mart_hotspots_seasonal

        WHERE month = ?

        ORDER BY
            avg_daily_species_richness DESC,
            active_observation_days DESC,
            grid_id
    """

    with get_connection() as connection:
        return connection.execute(query, [month]).df()


@st.cache_data(ttl=3600)
def load_hotspot_coverage(
    month: int,
    reference_start: date,
    reference_end: date,
) -> pd.DataFrame:
    """Load nationwide spatiotemporal coverage for a calendar month."""

    query = """
        WITH calendar_summary AS (
            SELECT
                COUNT(DISTINCT (year, month))
                    AS historical_months,
                COUNT(*) AS possible_calendar_days
            FROM main.dim_date
            WHERE month = ?
              AND date BETWEEN ? AND ?
        ),

        grid_summary AS (
            SELECT
                COUNT(*) AS total_grids
            FROM main.dim_grid
        ),

        observation_summary AS (
            SELECT
                COUNT(*) AS active_grids,

                COALESCE(
                    SUM(active_observation_days), 0
                ) AS active_grid_days,

                COALESCE(
                    SUM(total_observations), 0
                ) AS total_observations

            FROM main.mart_hotspots_seasonal
            WHERE month = ?
              AND reference_start_date = ?
              AND reference_end_date = ?
        )

        SELECT
            g.total_grids,
            c.historical_months,
            c.possible_calendar_days,

            g.total_grids * c.possible_calendar_days
                AS possible_grid_days,

            o.active_grids,
            o.active_grid_days,
            o.total_observations,

            o.active_grid_days::DOUBLE
                / NULLIF(
                    g.total_grids * c.possible_calendar_days,
                    0
                ) AS spatiotemporal_coverage,

            o.active_grids::DOUBLE
                / NULLIF(g.total_grids, 0)
                AS spatial_coverage

        FROM calendar_summary AS c
        CROSS JOIN grid_summary AS g
        CROSS JOIN observation_summary AS o
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [
                month,
                reference_start,
                reference_end,
                month,
                reference_start,
                reference_end,
            ],
        ).df()


@st.cache_data(ttl=3600)
def load_regional_species(
    grid_ids: tuple[str, ...],
    iso_week: int,
    reference_start: date,
    reference_end: date,
) -> pd.DataFrame:
    """Load aggregated species metrics for a selected region."""

    with get_connection() as connection:
        return get_regional_species(
            connection,
            grid_ids=list(grid_ids),
            iso_week=iso_week,
            reference_start=reference_start,
            reference_end=reference_end,
        )


@st.cache_data(ttl=3600)
def load_regional_coverage(
    grid_ids: tuple[str, ...],
    iso_week: int,
    reference_start: date,
    reference_end: date,
) -> pd.DataFrame:
    """Load observation coverage for the selected region."""

    with get_connection() as connection:
        return get_regional_coverage(
            connection,
            grid_ids=grid_ids,
            iso_week=iso_week,
            reference_start=reference_start,
            reference_end=reference_end,
        )


@st.cache_data(ttl=3600)
def load_hotspot_species(
    grid_id: str,
    month: int,
) -> pd.DataFrame:
    """Load historical species composition for a selected hotspot."""

    query = """
        SELECT
            species_key,
            scientific_name,
            common_name_de,
            observation_count,
            observation_days,
            active_observation_days,
            detection_frequency,
            relative_observation_share,
            mean_individual_count,
            individual_count_coverage

        FROM main.mart_find_bird_seasonal

        WHERE grid_id = ?
          AND month = ?
          AND observation_count > 0

        ORDER BY
            observation_count DESC,
            species_key
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [grid_id, month],
        ).df()


@st.cache_data(ttl=3600)
def load_hotspot_seasonal_pattern(
    grid_id: str,
) -> pd.DataFrame:
    """Load monthly diversity metrics for a selected hotspot."""

    query = """
        SELECT
            month,
            month_name,
            unique_species,
            avg_daily_species_richness,
            max_daily_species_richness,
            species_evenness,
            shannon_diversity,
            total_observations,
            active_observation_days,
            years_with_observations

        FROM main.mart_hotspots_seasonal

        WHERE grid_id = ?

        ORDER BY month
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            [grid_id],
        ).df()
