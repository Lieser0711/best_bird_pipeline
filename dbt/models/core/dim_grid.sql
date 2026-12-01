SELECT
    grid_id,
    geometry,
    centroid_x,
    centroid_y,
    centroid_latitude,
    centroid_longitude,
    area_km2

FROM {{ ref('stg_eea__reference_grid') }}