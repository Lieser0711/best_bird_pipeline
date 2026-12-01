SELECT
    grid_id,
    area_km2,
    ST_Area(geometry) / 1000000 AS calculated_area_km2

FROM {{ ref('dim_grid') }}

WHERE
    area_km2 IS NULL

    OR area_km2 NOT BETWEEN 99.99 AND 100.01

    OR ST_Area(geometry) / 1000000
        NOT BETWEEN 99.99 AND 100.01