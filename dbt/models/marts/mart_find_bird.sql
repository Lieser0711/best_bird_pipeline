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

species_monthly AS (

    SELECT
        daily.species_key,
        daily.grid_id,
        dates.month_start,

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
        dates.month_start

),

activity_monthly AS (

    SELECT
        activity.grid_id,
        dates.month_start,

        SUM(activity.total_observations)
            AS total_observations,

        SUM(activity.individual_count_sum)
            AS total_individual_count_sum,

        SUM(activity.individual_count_valid_n)
            AS total_individual_count_valid_n,

        COUNT(DISTINCT activity.date_id)
            AS active_observation_days

    FROM activity_daily AS activity

    INNER JOIN dates
        ON activity.date_id = dates.date_id

    GROUP BY
        activity.grid_id,
        dates.month_start

),

combined AS (

    SELECT
        species_monthly.*,

        activity_monthly.total_observations,
        activity_monthly.total_individual_count_sum,
        activity_monthly.total_individual_count_valid_n,
        activity_monthly.active_observation_days,

        DAY(LAST_DAY(species_monthly.month_start))
            AS days_in_month

    FROM species_monthly

    INNER JOIN activity_monthly
        ON species_monthly.grid_id = activity_monthly.grid_id

        AND species_monthly.month_start
            = activity_monthly.month_start

),

metrics AS (

    SELECT
        *,

        individual_count_sum::DOUBLE
            / NULLIF(individual_count_valid_n, 0)
            AS mean_individual_count,

        individual_count_valid_n::DOUBLE
            / NULLIF(observation_count, 0)
            AS individual_count_coverage,

        observation_count::DOUBLE
            / NULLIF(total_observations, 0)
            AS relative_observation_share,

        individual_count_sum::DOUBLE
            / NULLIF(total_individual_count_sum, 0)
            AS relative_individual_share,

        observation_days::DOUBLE
            / NULLIF(days_in_month, 0)
            AS observation_day_share,

        observation_days::DOUBLE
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

        dates.year,
        dates.month,
        dates.month_name,
        dates.year_month,
        metrics.month_start,
        metrics.days_in_month,

        metrics.observation_count,
        metrics.individual_count_sum,
        metrics.individual_count_valid_n,

        metrics.mean_individual_count,
        metrics.individual_count_coverage,
        metrics.relative_observation_share,
        metrics.relative_individual_share,

        metrics.observation_days,
        metrics.observation_day_share,
        metrics.active_day_detection_share,

        metrics.total_observations,
        metrics.total_individual_count_sum,
        metrics.total_individual_count_valid_n,
        metrics.active_observation_days

    FROM metrics

    INNER JOIN {{ ref('dim_species') }} AS species
        ON metrics.species_key = species.species_key

    INNER JOIN {{ ref('dim_grid') }} AS grid
        ON metrics.grid_id = grid.grid_id

    INNER JOIN dates
        ON metrics.month_start = dates.date

)

SELECT *
FROM final