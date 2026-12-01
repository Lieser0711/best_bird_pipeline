WITH expected AS (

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

    FROM {{ ref('int_species_grid_daily') }} AS daily

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON daily.date_id = dates.date_id

    GROUP BY
        daily.species_key,
        daily.grid_id,
        dates.month_start

),

actual AS (

    SELECT
        species_key,
        grid_id,
        month_start,
        observation_count,
        individual_count_sum,
        individual_count_valid_n,
        observation_days

    FROM {{ ref('mart_find_bird') }}

)

SELECT
    COALESCE(expected.species_key, actual.species_key)
        AS species_key,

    COALESCE(expected.grid_id, actual.grid_id)
        AS grid_id,

    COALESCE(expected.month_start, actual.month_start)
        AS month_start,

    expected.observation_count AS expected_count,
    actual.observation_count AS actual_count

FROM expected

FULL OUTER JOIN actual
    ON expected.species_key = actual.species_key

    AND expected.grid_id = actual.grid_id

    AND expected.month_start = actual.month_start

WHERE
    expected.species_key IS NULL

    OR actual.species_key IS NULL

    OR expected.observation_count
        IS DISTINCT FROM actual.observation_count

    OR expected.individual_count_sum
        IS DISTINCT FROM actual.individual_count_sum

    OR expected.individual_count_valid_n
        IS DISTINCT FROM actual.individual_count_valid_n

    OR expected.observation_days
        IS DISTINCT FROM actual.observation_days