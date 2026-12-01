WITH source_data AS (

    SELECT *
    FROM {{ source('eea', 'reference_grid') }}

),

standardized AS (

    SELECT
        CAST(grid_id AS VARCHAR) AS grid_id,
        geometry,

        CAST(centroid_x AS DOUBLE) AS centroid_x,
        CAST(centroid_y AS DOUBLE) AS centroid_y,

        CAST(centroid_latitude AS DOUBLE)
            AS centroid_latitude,

        CAST(centroid_longitude AS DOUBLE)
            AS centroid_longitude,

        CAST(area_km2 AS DOUBLE) AS area_km2

    FROM source_data

)

SELECT *
FROM standardized