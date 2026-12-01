SELECT
    grid_id,
    month_start,

    SUM(relative_observation_share)
        AS observation_share_sum,

    SUM(relative_individual_share)
        AS individual_share_sum,

    MAX(total_individual_count_sum)
        AS total_individual_count_sum

FROM {{ ref('mart_find_bird') }}

GROUP BY
    grid_id,
    month_start

HAVING
    ABS(SUM(relative_observation_share) - 1.0) > 0.000001

    OR (
        MAX(total_individual_count_sum) > 0

        AND (
            SUM(relative_individual_share) IS NULL

            OR ABS(
                SUM(relative_individual_share) - 1.0
            ) > 0.000001
        )
    )