SELECT
    species_key,
    grid_id,
    month_start,
    COUNT(*) AS row_count

FROM {{ ref('mart_find_bird') }}

GROUP BY
    species_key,
    grid_id,
    month_start

HAVING COUNT(*) > 1