SELECT *

FROM {{ ref('mart_find_bird_seasonal') }}

WHERE
    (
        observation_count = 0

        AND (
            observation_days != 0
            OR years_with_detections != 0
            OR detection_frequency != 0
            OR relative_observation_share != 0
            OR individual_count_valid_n != 0
            OR individual_count_coverage IS NOT NULL
        )
    )

    OR (
        observation_count > 0

        AND (
            observation_days <= 0
            OR years_with_detections <= 0
            OR individual_count_coverage IS NULL
        )
    )

    OR (
        individual_count_valid_n = 0

        AND (
            individual_count_sum IS NOT NULL
            OR mean_individual_count IS NOT NULL
        )
    )

    OR (
        individual_count_valid_n > 0

        AND (
            individual_count_sum IS NULL
            OR mean_individual_count IS NULL
        )
    )