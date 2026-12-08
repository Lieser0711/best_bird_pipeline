WITH expected AS (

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

    FROM {{ ref('int_species_grid_daily') }} AS daily

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON daily.date_id = dates.date_id

    WHERE dates.date BETWEEN
        DATE '{{ var("historical_reference_start") }}'
        AND DATE '{{ var("historical_reference_end") }}'

    GROUP BY
        daily.species_key,
        daily.grid_id,
        dates.month

),

actual AS (

    SELECT
        species_key,
        grid_id,
        month,
        observation_count,
        observation_days,
        years_with_detections,
        individual_count_sum,
        individual_count_valid_n

    FROM {{ ref('mart_find_bird_seasonal') }}

    WHERE observation_count > 0

)

SELECT
    COALESCE(expected.species_key, actual.species_key)
        AS species_key,

    COALESCE(expected.grid_id, actual.grid_id)
        AS grid_id,

    COALESCE(expected.month, actual.month)
        AS month,

    expected.observation_count AS expected_observations,
    actual.observation_count AS actual_observations

FROM expected

FULL OUTER JOIN actual
    ON expected.species_key = actual.species_key
    AND expected.grid_id = actual.grid_id
    AND expected.month = actual.month

WHERE
    expected.observation_count
        IS DISTINCT FROM actual.observation_count

    OR expected.observation_days
        IS DISTINCT FROM actual.observation_days

    OR expected.years_with_detections
        IS DISTINCT FROM actual.years_with_detections

    OR expected.individual_count_sum
        IS DISTINCT FROM actual.individual_count_sum

    OR expected.individual_count_valid_n
        IS DISTINCT FROM actual.individual_count_valid_n