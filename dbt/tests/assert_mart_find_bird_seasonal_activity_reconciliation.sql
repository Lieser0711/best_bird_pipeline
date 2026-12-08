WITH expected AS (

    SELECT
        daily.grid_id,
        dates.month,

        SUM(daily.total_observations)
            AS total_observations,

        COUNT(DISTINCT daily.date_id)
            AS active_observation_days,

        COUNT(DISTINCT dates.year)
            AS years_with_observations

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

    SELECT DISTINCT
        grid_id,
        month,
        total_observations,
        active_observation_days,
        years_with_observations

    FROM {{ ref('mart_find_bird_seasonal') }}

)

SELECT
    COALESCE(expected.grid_id, actual.grid_id)
        AS grid_id,

    COALESCE(expected.month, actual.month)
        AS month,

    expected.total_observations
        AS expected_observations,

    actual.total_observations
        AS actual_observations,

    expected.active_observation_days
        AS expected_active_days,

    actual.active_observation_days
        AS actual_active_days,

    expected.years_with_observations
        AS expected_active_years,

    actual.years_with_observations
        AS actual_active_years

FROM expected

FULL OUTER JOIN actual
    ON expected.grid_id = actual.grid_id
    AND expected.month = actual.month

WHERE
    expected.total_observations
        IS DISTINCT FROM actual.total_observations

    OR expected.active_observation_days
        IS DISTINCT FROM actual.active_observation_days

    OR expected.years_with_observations
        IS DISTINCT FROM actual.years_with_observations