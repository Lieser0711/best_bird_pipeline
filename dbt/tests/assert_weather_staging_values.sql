SELECT *

FROM {{ ref('stg_open_meteo__daily') }}

WHERE
    NOT ISFINITE(requested_latitude)

    OR NOT ISFINITE(requested_longitude)

    OR NOT ISFINITE(weather_latitude)

    OR NOT ISFINITE(weather_longitude)

    OR requested_latitude NOT BETWEEN -90 AND 90

    OR requested_longitude NOT BETWEEN -180 AND 180

    OR weather_latitude NOT BETWEEN -90 AND 90

    OR weather_longitude NOT BETWEEN -180 AND 180

    OR (
        elevation_m IS NOT NULL
        AND NOT ISFINITE(elevation_m)
    )

    OR (
        temperature_mean_c IS NOT NULL
        AND (
            NOT ISFINITE(temperature_mean_c)
            OR temperature_mean_c NOT BETWEEN -90 AND 60
        )
    )

    OR (
        precipitation_sum_mm IS NOT NULL
        AND (
            NOT ISFINITE(precipitation_sum_mm)
            OR precipitation_sum_mm < 0
        )
    )

    OR (
        wind_speed_max_kmh IS NOT NULL
        AND (
            NOT ISFINITE(wind_speed_max_kmh)
            OR wind_speed_max_kmh < 0
        )
    )