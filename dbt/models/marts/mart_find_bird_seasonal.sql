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

species AS (

    SELECT *
    FROM {{ ref('dim_species') }}

),

grids AS (

    SELECT *
    FROM {{ ref('dim_grid') }}

),

species_seasonal AS (

    SELECT
        daily.species_key,
        daily.grid_id,
        dates.month,

        SUM(daily.observation_count)
            AS observation_count,

        COUNT(DISTINCT daily.date_id)
            AS observation_days,

        COUNT(DISTINCT dates.year)
            AS years_with_detections,

        SUM(daily.individual_count_sum)
            AS individual_count_sum,

        SUM(daily.individual_count_valid_n)
            AS individual_count_valid_n

    FROM species_daily AS daily

    INNER JOIN dates
        ON daily.date_id = dates.date_id

    GROUP BY
        daily.species_key,
        daily.grid_id,
        dates.month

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
            AS years_with_observations

    FROM activity_daily AS daily

    INNER JOIN dates
        ON daily.date_id = dates.date_id

    GROUP BY
        daily.grid_id,
        dates.month,
        dates.month_name

),

species_grid_months AS (

    SELECT
        species.species_key,
        activity.grid_id,
        activity.month,
        activity.month_name,
        activity.total_observations,
        activity.active_observation_days,
        activity.years_with_observations

    FROM activity_seasonal AS activity

    CROSS JOIN species

),

combined AS (

    SELECT
        combinations.species_key,
        combinations.grid_id,
        combinations.month,
        combinations.month_name,

        COALESCE(
            observations.observation_count, 0
        ) AS observation_count,

        COALESCE(
            observations.observation_days, 0
        ) AS observation_days,

        COALESCE(
            observations.years_with_detections, 0
        ) AS years_with_detections,

        observations.individual_count_sum,

        COALESCE(
            observations.individual_count_valid_n, 0
        ) AS individual_count_valid_n,

        combinations.total_observations,
        combinations.active_observation_days,
        combinations.years_with_observations

    FROM species_grid_months AS combinations

    LEFT JOIN species_seasonal AS observations
        ON combinations.species_key = observations.species_key
        AND combinations.grid_id = observations.grid_id
        AND combinations.month = observations.month

),

metrics AS (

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

),

final AS (

    SELECT
        metrics.species_key,
        species.scientific_name,
        species.common_name_de,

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

        metrics.observation_count,
        metrics.observation_days,
        metrics.active_observation_days,
        metrics.detection_frequency,

        metrics.years_with_detections,
        metrics.years_with_observations,

        metrics.individual_count_sum,
        metrics.individual_count_valid_n,
        metrics.mean_individual_count,
        metrics.individual_count_coverage,

        metrics.total_observations,
        metrics.relative_observation_share

    FROM metrics

    INNER JOIN species
        ON metrics.species_key = species.species_key

    INNER JOIN grids
        ON metrics.grid_id = grids.grid_id

)

SELECT *
FROM final