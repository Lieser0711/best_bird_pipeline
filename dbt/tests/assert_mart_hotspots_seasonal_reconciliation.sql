WITH expected AS (

    SELECT
        daily.grid_id,
        dates.month,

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

    FROM {{ ref('int_observation_activity_daily') }} AS daily

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON daily.date_id = dates.date_id

    WHERE dates.date BETWEEN
        DATE '{{ var("historical_reference_start") }}'
        AND DATE '{{ var("historical_reference_end") }}'

    GROUP BY
        daily.grid_id,
        dates.month

),

actual AS (

    SELECT
        grid_id,
        month,
        total_observations,
        active_observation_days,
        years_with_observations,
        daily_species_richness_sum,
        max_daily_species_richness,
        total_individual_count_sum,
        total_individual_count_valid_n

    FROM {{ ref('mart_hotspots_seasonal') }}

),

missing_rows AS (

    SELECT * FROM expected
    EXCEPT ALL
    SELECT * FROM actual

),

unexpected_rows AS (

    SELECT * FROM actual
    EXCEPT ALL
    SELECT * FROM expected

)

SELECT
    'missing_row' AS error_type,
    *

FROM missing_rows

UNION ALL

SELECT
    'unexpected_row' AS error_type,
    *

FROM unexpected_rows