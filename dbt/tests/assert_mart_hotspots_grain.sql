SELECT
    grid_id,
    month_start,
    COUNT(*) AS row_count

FROM {{ ref('mart_hotspots') }}

GROUP BY
    grid_id,
    month_start

HAVING COUNT(*) > 1