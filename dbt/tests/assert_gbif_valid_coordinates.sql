SELECT
    gbif_id,
    latitude,
    longitude,
    coordinate_uncertainty_m

FROM {{ ref('stg_gbif__observations_valid') }}

WHERE
    latitude IS NULL
    OR longitude IS NULL
    OR NOT ISFINITE(latitude)
    OR NOT ISFINITE(longitude)
    OR latitude NOT BETWEEN -90 AND 90
    OR longitude NOT BETWEEN -180 AND 180
    OR coordinate_uncertainty_m < 0
    OR coordinate_uncertainty_m > 10000