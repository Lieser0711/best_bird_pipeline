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

),

species_weekly AS (

    SELECT
        daily.species_key,
        daily.grid_id,
        dates.week_start,

        SUM(daily.observation_count)
            AS observation_count,

        SUM(daily.individual_count_sum)
            AS individual_count_sum,

        SUM(daily.individual_count_valid_n)
            AS individual_count_valid_n,

        COUNT(DISTINCT daily.date_id)
            AS observation_days

    FROM species_daily AS daily

    INNER JOIN dates
        ON daily.date_id = dates.date_id

    GROUP BY
        daily.species_key,
        daily.grid_id,
        dates.week_start

),

activity_weekly AS (

    SELECT
        daily.grid_id,
        dates.week_start,

        SUM(daily.total_observations)
            AS total_observations,

        SUM(daily.individual_count_sum)
            AS total_individual_count_sum,

        SUM(daily.individual_count_valid_n)
            AS total_individual_count_valid_n,

        COUNT(DISTINCT daily.date_id)
            AS active_observation_days

    FROM activity_daily AS daily

    INNER JOIN dates
        ON daily.date_id = dates.date_id

    GROUP BY
        daily.grid_id,
        dates.week_start

),

combined AS (

    SELECT
        species_weekly.*,

        activity_weekly.total_observations,
        activity_weekly.total_individual_count_sum,
        activity_weekly.total_individual_count_valid_n,
        activity_weekly.active_observation_days,

        7 AS days_in_week

    FROM species_weekly

    INNER JOIN activity_weekly
        ON species_weekly.grid_id = activity_weekly.grid_id
        AND species_weekly.week_start = activity_weekly.week_start

),

metrics AS (

    SELECT
        *,

        individual_count_sum
            / NULLIF(individual_count_valid_n, 0)
            AS mean_individual_count,

        individual_count_valid_n
            / NULLIF(observation_count, 0)
            AS individual_count_coverage,

        observation_count
            / NULLIF(total_observations, 0)
            AS relative_observation_share,

        individual_count_sum
            / NULLIF(total_individual_count_sum, 0)
            AS relative_individual_share,

        observation_days
            / NULLIF(days_in_week, 0)
            AS observation_day_share,

        observation_days
            / NULLIF(active_observation_days, 0)
            AS active_day_detection_share

    FROM combined

),

final AS (

    SELECT
        metrics.species_key,
        species.scientific_name,
        species.common_name_de,

        metrics.grid_id,
        grid.centroid_latitude,
        grid.centroid_longitude,

        dates.iso_year,
        dates.iso_week,
        dates.year_week,

        metrics.week_start,
        CAST(
            metrics.week_start + INTERVAL '6 days'
            AS DATE
        ) AS week_end,

        metrics.days_in_week,

        metrics.observation_count,
        metrics.individual_count_sum,
        metrics.individual_count_valid_n,
        metrics.mean_individual_count,
        metrics.individual_count_coverage,

        metrics.total_observations,
        metrics.total_individual_count_sum,
        metrics.total_individual_count_valid_n,

        metrics.relative_observation_share,
        metrics.relative_individual_share,

        metrics.observation_days,
        metrics.active_observation_days,
        metrics.observation_day_share,
        metrics.active_day_detection_share

    FROM metrics

    INNER JOIN {{ ref('dim_species') }} AS species
        ON metrics.species_key = species.species_key

    INNER JOIN {{ ref('dim_grid') }} AS grid
        ON metrics.grid_id = grid.grid_id

    INNER JOIN dates
        ON metrics.week_start = dates.date

)

SELECT *
FROM final