SELECT
    species_key,
    grid_id,
    week_start,
    COUNT(*) AS row_count

FROM {{ ref('mart_region_species') }}

GROUP BY
    species_key,
    grid_id,
    week_start

HAVING COUNT(*) > 1