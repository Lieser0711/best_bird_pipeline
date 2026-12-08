WITH species_daily AS (

    SELECT *
    FROM {{ ref('int_species_grid_daily') }}

),

activity_daily AS (

    SELECT *
    FROM {{ ref('int_observation_activity_daily') }}

),

dates AS (

    SELECT *
    FROM {{ ref('dim_date') }}

    WHERE date BETWEEN
        DATE '{{ var("historical_reference_start") }}'
        AND DATE '{{ var("historical_reference_end") }}'

),

grids AS (

    SELECT *
    FROM {{ ref('dim_grid') }}

),

species_seasonal AS (

    SELECT
        daily.grid_id,
        dates.month,
        daily.species_key,

        SUM(daily.observation_count)
            AS observation_count

    FROM species_daily AS daily

    INNER JOIN dates
        ON daily.date_id = dates.date_id

    GROUP BY
        daily.grid_id,
        dates.month,
        daily.species_key

),

species_shares AS (

    SELECT
        *,

        observation_count
            / NULLIF(
                SUM(observation_count) OVER (
                    PARTITION BY grid_id, month
                ),
                0
            ) AS relative_observation_share

    FROM species_seasonal

),

diversity_seasonal AS (

    SELECT
        grid_id,
        month,

        COUNT(DISTINCT species_key)
            AS unique_species,

        CASE
            WHEN COUNT(DISTINCT species_key) = 1
            THEN 0.0

            ELSE -SUM(
                relative_observation_share
                * LN(NULLIF(relative_observation_share, 0))
            )
        END AS shannon_diversity

    FROM species_shares

    GROUP BY
        grid_id,
        month

),

activity_seasonal AS (

    SELECT
        daily.grid_id,
        dates.month,
        dates.month_name,

        SUM(daily.total_observations)
            AS total_observations,

        COUNT(DISTINCT daily.date_id)
            AS active_observation_days,

        COUNT(DISTINCT dates.year)
            AS years_with_observations,

        SUM(daily.unique_species)
            AS daily_species_richness_sum,

        MAX(daily.unique_species)
            AS max_daily_species_richness,

        SUM(daily.individual_count_sum)
            AS total_individual_count_sum,

        SUM(daily.individual_count_valid_n)
            AS total_individual_count_valid_n

    FROM activity_daily AS daily

    INNER JOIN dates
        ON daily.date_id = dates.date_id

    GROUP BY
        daily.grid_id,
        dates.month,
        dates.month_name

),

combined AS (

    SELECT
        activity.*,

        diversity.unique_species,
        diversity.shannon_diversity

    FROM activity_seasonal AS activity

    INNER JOIN diversity_seasonal AS diversity
        ON activity.grid_id = diversity.grid_id
        AND activity.month = diversity.month

),

metrics AS (

    SELECT
        *,

        daily_species_richness_sum
            / NULLIF(active_observation_days, 0)
            AS avg_daily_species_richness,

        CASE
            WHEN unique_species > 1
            THEN shannon_diversity / LN(unique_species)
            ELSE NULL
        END AS species_evenness,

        total_observations
            / NULLIF(active_observation_days, 0)
            AS mean_daily_observations,

        total_individual_count_valid_n
            / NULLIF(total_observations, 0)
            AS individual_count_coverage

    FROM combined

),

final AS (

    SELECT
        metrics.grid_id,
        grids.centroid_latitude,
        grids.centroid_longitude,

        metrics.month,
        metrics.month_name,

        DATE '{{ var("historical_reference_start") }}'
            AS reference_start_date,

        DATE '{{ var("historical_reference_end") }}'
            AS reference_end_date,

        YEAR(DATE '{{ var("historical_reference_end") }}')
            - YEAR(DATE '{{ var("historical_reference_start") }}')
            + 1 AS reference_years,

        metrics.years_with_observations,

        metrics.unique_species,
        metrics.avg_daily_species_richness,
        metrics.max_daily_species_richness,
        metrics.daily_species_richness_sum,

        metrics.shannon_diversity,
        metrics.species_evenness,

        metrics.total_observations,
        metrics.active_observation_days,
        metrics.mean_daily_observations,

        metrics.total_individual_count_sum,
        metrics.total_individual_count_valid_n,
        metrics.individual_count_coverage

    FROM metrics

    INNER JOIN grids
        ON metrics.grid_id = grids.grid_id

)

SELECT *
FROM final