WITH weekly_shares AS (

    SELECT
        grid_id,
        week_start,

        SUM(relative_observation_share)
            AS observation_share_sum,

        SUM(relative_individual_share)
            AS individual_share_sum,

        MAX(total_individual_count_sum)
            AS total_individual_count_sum

    FROM {{ ref('mart_region_species') }}

    GROUP BY
        grid_id,
        week_start

)

SELECT *

FROM weekly_shares

WHERE
    ABS(observation_share_sum - 1.0) > 0.000001

    OR (
        total_individual_count_sum > 0

        AND (
            individual_share_sum IS NULL
            OR ABS(individual_share_sum - 1.0) > 0.000001
        )
    )