SELECT
    grid_id,
    month,

    SUM(relative_observation_share)
        AS total_relative_share,

    SUM(observation_count)
        AS summed_observations,

    MIN(total_observations)
        AS min_total_observations,

    MAX(total_observations)
        AS max_total_observations

FROM {{ ref('mart_find_bird_seasonal') }}

GROUP BY
    grid_id,
    month

HAVING
    ABS(SUM(relative_observation_share) - 1) > 0.000001

    OR MIN(total_observations) != MAX(total_observations)

    OR SUM(observation_count) != MAX(total_observations)