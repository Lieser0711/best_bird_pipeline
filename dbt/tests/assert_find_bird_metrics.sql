SELECT *

FROM {{ ref('mart_find_bird') }}

WHERE
    observation_count <= 0

    OR observation_count > total_observations

    OR individual_count_valid_n < 0

    OR individual_count_valid_n > observation_count

    OR individual_count_valid_n
        > total_individual_count_valid_n

    OR individual_count_sum < 0

    OR mean_individual_count < 0

    OR observation_days <= 0

    OR observation_days > observation_count

    OR observation_days > active_observation_days

    OR active_observation_days > days_in_month

    OR days_in_month NOT BETWEEN 28 AND 31

    OR individual_count_coverage NOT BETWEEN 0 AND 1

    OR relative_observation_share NOT BETWEEN 0 AND 1

    OR relative_individual_share NOT BETWEEN 0 AND 1

    OR observation_day_share NOT BETWEEN 0 AND 1

    OR active_day_detection_share NOT BETWEEN 0 AND 1