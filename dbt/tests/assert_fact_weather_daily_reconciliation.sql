WITH staging_count AS (

    SELECT COUNT(*) AS row_count

    FROM {{ ref('stg_open_meteo__daily') }}

),

fact_count AS (

    SELECT COUNT(*) AS row_count

    FROM {{ ref('fact_weather_daily') }}

)

SELECT
    staging_count.row_count AS staging_rows,
    fact_count.row_count AS fact_rows

FROM staging_count
CROSS JOIN fact_count

WHERE staging_count.row_count != fact_count.row_count