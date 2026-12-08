SELECT
    species_key,
    grid_id,
    date_id,
    COUNT(*) AS row_count

FROM {{ ref('mart_region_species_daily') }}

GROUP BY
    species_key,
    grid_id,
    date_id

HAVING COUNT(*) > 1