SELECT
    grid_id,
    month,
    COUNT(*) AS row_count

FROM {{ ref('mart_hotspots_seasonal') }}

GROUP BY
    grid_id,
    month

HAVING COUNT(*) > 1