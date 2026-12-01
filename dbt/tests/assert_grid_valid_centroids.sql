SELECT
    grid_id,
    centroid_x,
    centroid_y,
    centroid_latitude,
    centroid_longitude

FROM {{ ref('dim_grid') }}

WHERE
    centroid_x IS NULL
    OR centroid_y IS NULL

    OR centroid_latitude IS NULL
    OR centroid_longitude IS NULL

    OR centroid_latitude NOT BETWEEN -90 AND 90
    OR centroid_longitude NOT BETWEEN -180 AND 180

    OR NOT ST_Covers(
        geometry,
        ST_SetCRS(
            ST_Point(centroid_x, centroid_y),
            'EPSG:3035'
        )
    )