SELECT
    grid_id,
    weather_date,
    COUNT(*) AS row_count

FROM {{ ref('stg_open_meteo__daily') }}

GROUP BY
    grid_id,
    weather_date

HAVING COUNT(*) > 1