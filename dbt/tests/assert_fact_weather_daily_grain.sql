SELECT
    grid_id,
    date_id,
    COUNT(*) AS row_count

FROM {{ ref('fact_weather_daily') }}

GROUP BY
    grid_id,
    date_id

HAVING COUNT(*) > 1