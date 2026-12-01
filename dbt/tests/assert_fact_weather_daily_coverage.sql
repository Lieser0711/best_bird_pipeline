WITH target_grid_months AS (

    SELECT DISTINCT
        activity.grid_id,
        dates.month_start

    FROM {{ ref('int_observation_activity_daily') }} AS activity

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON activity.date_id = dates.date_id

    WHERE dates.month_start = DATE '2025-06-01'

),

expected_grid_dates AS (

    SELECT
        target_grid_months.grid_id,
        dates.date_id

    FROM target_grid_months

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON target_grid_months.month_start = dates.month_start

),

actual_grid_dates AS (

    SELECT
        grid_id,
        date_id

    FROM {{ ref('fact_weather_daily') }}

)

SELECT
    expected.grid_id,
    expected.date_id

FROM expected_grid_dates AS expected

LEFT JOIN actual_grid_dates AS actual
    ON expected.grid_id = actual.grid_id
    AND expected.date_id = actual.date_id

WHERE actual.date_id IS NULL