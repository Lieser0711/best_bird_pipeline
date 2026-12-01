SELECT
    grid_id,
    date_id,
    COUNT(*) AS row_count

FROM {{ ref('int_observation_activity_daily') }}

GROUP BY
    grid_id,
    date_id

HAVING COUNT(*) > 1