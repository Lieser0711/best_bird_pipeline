SELECT
    -- Grid identifiers and geometry
    grid_id,
    geometry,

    -- Spatial attributes
    centroid_x,
    centroid_y,
    centroid_latitude,
    centroid_longitude,
    area_km2,

    -- Federal state
    state_code,
    state_name,

    -- District
    district_code,
    district_name,
    district_type,
    district_overlap_share,

    -- Municipality
    municipality_code,
    municipality_name,
    municipality_type,
    municipality_overlap_share

FROM {{ ref('stg_eea__reference_grid') }}