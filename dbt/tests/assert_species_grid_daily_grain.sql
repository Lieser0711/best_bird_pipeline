SELECT
    species_key,
    grid_id,
    date_id,
    COUNT(*) AS row_count

FROM {{ ref('int_species_grid_daily') }}

GROUP BY
    species_key,
    grid_id,
    date_id

HAVING COUNT(*) > 1