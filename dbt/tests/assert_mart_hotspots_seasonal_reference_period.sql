WITH reference_calendar AS (

    SELECT
        month,
        COUNT(*) AS possible_days,
        COUNT(DISTINCT year) AS possible_years

    FROM {{ ref('dim_date') }}

    WHERE date BETWEEN
        DATE '{{ var("historical_reference_start") }}'
        AND DATE '{{ var("historical_reference_end") }}'

    GROUP BY month

)

SELECT mart.*

FROM {{ ref('mart_hotspots_seasonal') }} AS mart

LEFT JOIN reference_calendar AS calendar
    ON mart.month = calendar.month

WHERE
    calendar.month IS NULL

    OR reference_start_date
        <> DATE '{{ var("historical_reference_start") }}'

    OR reference_end_date
        <> DATE '{{ var("historical_reference_end") }}'

    OR reference_start_date > reference_end_date

    OR reference_years <> (
        YEAR(reference_end_date)
        - YEAR(reference_start_date)
        + 1
    )

    OR years_with_observations < 1

    OR years_with_observations > calendar.possible_years

    OR active_observation_days > calendar.possible_days

    OR active_observation_days < years_with_observations