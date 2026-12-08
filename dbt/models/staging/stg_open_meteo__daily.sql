{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        on_schema_change='fail',
        pre_hook="{{ delete_weather_period() }}"
    )
}}

{% set weather_source = source('open_meteo', 'daily') %}

WITH source_data AS (

    SELECT *
    FROM read_parquet(
        {{ weather_source_paths() }},
        hive_partitioning = false
    )

),

renamed_and_cast AS (

    SELECT
        NULLIF(TRIM(CAST(grid_id AS VARCHAR)), '') AS grid_id,

        CAST(weather_date AS DATE) AS weather_date,

        CAST(requested_latitude AS DOUBLE)
            AS requested_latitude,

        CAST(requested_longitude AS DOUBLE)
            AS requested_longitude,

        CAST(latitude AS DOUBLE)
            AS weather_latitude,

        CAST(longitude AS DOUBLE)
            AS weather_longitude,

        CAST(elevation AS DOUBLE)
            AS elevation_m,

        CAST(temperature_2m_mean AS DOUBLE)
            AS temperature_mean_c,

        CAST(precipitation_sum AS DOUBLE)
            AS precipitation_sum_mm,

        CAST(wind_speed_10m_max AS DOUBLE)
            AS wind_speed_max_kmh,

        CAST(weather_model AS VARCHAR)
            AS weather_model,

        CAST(timezone AS VARCHAR)
            AS timezone,

        CAST(extraction_source AS VARCHAR)
            AS extraction_source,

        CAST(extracted_at AS TIMESTAMPTZ)
            AS extracted_at

    FROM source_data

),

quality_flags AS (

    SELECT
        *,

        temperature_mean_c IS NOT NULL
            AS has_temperature,

        precipitation_sum_mm IS NOT NULL
            AS has_precipitation,

        wind_speed_max_kmh IS NOT NULL
            AS has_wind_speed

    FROM renamed_and_cast

),

final AS (

    SELECT
        *,

        (
            has_temperature
            AND has_precipitation
            AND has_wind_speed
        ) AS is_weather_complete

    FROM quality_flags

)

SELECT *
FROM final