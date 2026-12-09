WITH source_data AS (

    SELECT *
    FROM {{ source('eea', 'reference_grid') }}

),

renamed_and_cast AS (

    SELECT
        -- Grid identifiers and geometry
        CAST(grid_id AS VARCHAR) AS grid_id,
        geometry,

        -- Spatial attributes
        CAST(centroid_x AS DOUBLE) AS centroid_x,
        CAST(centroid_y AS DOUBLE) AS centroid_y,
        CAST(centroid_latitude AS DOUBLE) AS centroid_latitude,
        CAST(centroid_longitude AS DOUBLE) AS centroid_longitude,
        CAST(area_km2 AS DOUBLE) AS area_km2,

        -- Federal state
        CAST(state_code AS VARCHAR) AS state_code,
        CAST(state_name AS VARCHAR) AS state_name,

        -- District
        CAST(district_code AS VARCHAR) AS district_code,
        CAST(district_name AS VARCHAR) AS district_name,
        CAST(district_type AS VARCHAR) AS district_type,
        CAST(district_overlap_share AS DOUBLE) AS district_overlap_share,

        -- Municipality
        CAST(municipality_code AS VARCHAR) AS municipality_code,
        CAST(municipality_name AS VARCHAR) AS municipality_name,
        CAST(municipality_type AS VARCHAR) AS municipality_type,
        CAST(municipality_overlap_share AS DOUBLE) AS municipality_overlap_share

    FROM source_data

)

SELECT *
FROM renamed_and_cast