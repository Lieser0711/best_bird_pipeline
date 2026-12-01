SELECT
    grid_id,
    geometry

FROM {{ ref('dim_grid') }}

WHERE
    geometry IS NULL
    OR NOT ST_IsValid(geometry)
    OR ST_IsEmpty(geometry)