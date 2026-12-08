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
        daily.grid_id,
        dates.month_start,
        daily.species_key,

        SUM(daily.observation_count)
            AS observation_count

    FROM species_daily AS daily

    INNER JOIN dates
        ON daily.date_id = dates.date_id

    GROUP BY
        daily.grid_id,
        dates.month_start,
        daily.species_key

),

species_shares AS (

    SELECT
        *,

        observation_count
            / NULLIF(
                SUM(observation_count) OVER (
                    PARTITION BY grid_id, month_start
                ),
                0
            ) AS species_observation_share

    FROM species_monthly

),

diversity_monthly AS (

    SELECT
        grid_id,
        month_start,

        COUNT(DISTINCT species_key)
            AS unique_species,

        -SUM(
            species_observation_share
            * LN(NULLIF(species_observation_share, 0))
        ) AS shannon_diversity

    FROM species_shares

    GROUP BY
        grid_id,
        month_start

),

activity_monthly AS (

    SELECT
        daily.grid_id,
        dates.month_start,

        SUM(daily.total_observations)
            AS total_observations,

        COUNT(DISTINCT daily.date_id)
            AS active_observation_days,

        AVG(daily.unique_species)
            AS avg_daily_species_richness,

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
        dates.month_start

),

combined AS (

    SELECT
        diversity.grid_id,
        diversity.month_start,

        diversity.unique_species,
        diversity.shannon_diversity,

        activity.avg_daily_species_richness,
        activity.max_daily_species_richness,

        activity.total_observations,
        activity.active_observation_days,

        activity.total_individual_count_sum,
        activity.total_individual_count_valid_n,

        DAY(LAST_DAY(diversity.month_start))
            AS days_in_month

    FROM diversity_monthly AS diversity

    INNER JOIN activity_monthly AS activity
        ON diversity.grid_id = activity.grid_id
        AND diversity.month_start = activity.month_start

),

metrics AS (

    SELECT
        *,

        CASE
            WHEN unique_species > 1

            THEN shannon_diversity
                / LN(unique_species)

            ELSE NULL

        END AS species_evenness,

        active_observation_days
            / NULLIF(days_in_month, 0)
            AS observation_activity_share,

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
        grid.centroid_latitude,
        grid.centroid_longitude,

        dates.year,
        dates.month,
        dates.month_name,
        dates.year_month,

        metrics.month_start,
        metrics.days_in_month,

        metrics.unique_species,
        metrics.avg_daily_species_richness,
        metrics.max_daily_species_richness,

        metrics.shannon_diversity,
        metrics.species_evenness,

        metrics.total_observations,
        metrics.active_observation_days,
        metrics.observation_activity_share,
        metrics.mean_daily_observations,

        metrics.total_individual_count_sum,
        metrics.total_individual_count_valid_n,
        metrics.individual_count_coverage

    FROM metrics

    INNER JOIN {{ ref('dim_grid') }} AS grid
        ON metrics.grid_id = grid.grid_id

    INNER JOIN dates
        ON metrics.month_start = dates.date

)

SELECT *
FROM final