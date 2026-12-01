WITH weather AS (

    SELECT *
    FROM {{ ref('stg_open_meteo__daily') }}

),

grids AS (

    SELECT grid_id
    FROM {{ ref('dim_grid') }}

),

dates AS (

    SELECT
        date_id,
        date
    FROM {{ ref('dim_date') }}

),

final AS (

    SELECT
        grids.grid_id,

        dates.date_id,

        weather.weather_date,

        -- Weather measures

        weather.temperature_mean_c,

        weather.precipitation_sum_mm,

        weather.wind_speed_max_kmh,

        -- Weather location

        weather.weather_latitude,

        weather.weather_longitude,

        weather.elevation_m,

        -- Data quality

        weather.has_temperature,

        weather.has_precipitation,

        weather.has_wind_speed,

        weather.is_weather_complete,

        -- Technical metadata

        weather.weather_model,

        weather.timezone,

        weather.extraction_source,

        weather.extracted_at

    FROM weather

    LEFT JOIN grids
        ON weather.grid_id = grids.grid_id

    LEFT JOIN dates
        ON weather.weather_date = dates.date

)

SELECT *
FROM final