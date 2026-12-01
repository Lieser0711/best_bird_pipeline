SELECT
    observations.gbif_id,
    observations.grid_id

FROM {{ ref('fact_observation') }} AS observations

INNER JOIN {{ ref('dim_grid') }} AS grid
    ON observations.grid_id = grid.grid_id

WHERE NOT ST_Covers(
    grid.geometry,
    observations.observation_geometry
)