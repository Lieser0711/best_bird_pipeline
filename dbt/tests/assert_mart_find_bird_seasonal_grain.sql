SELECT
    species_key,
    grid_id,
    month,
    COUNT(*) AS row_count

FROM {{ ref('mart_find_bird_seasonal') }}

GROUP BY
    species_key,
    grid_id,
    month

HAVING COUNT(*) > 1