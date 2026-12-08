SELECT *

FROM {{ ref('mart_find_bird_seasonal') }}

WHERE
    month NOT BETWEEN 1 AND 12

    OR observation_count < 0

    OR total_observations <= 0

    OR observation_count > total_observations

    OR observation_days < 0

    OR active_observation_days <= 0

    OR observation_days > active_observation_days

    OR observation_days > observation_count

    OR years_with_detections < 0

    OR years_with_observations <= 0

    OR years_with_detections > years_with_observations

    OR years_with_detections > observation_days

    OR years_with_observations > active_observation_days

    OR individual_count_valid_n < 0

    OR individual_count_valid_n > observation_count

    OR individual_count_sum < 0

    OR mean_individual_count < 0

    OR detection_frequency NOT BETWEEN 0 AND 1

    OR relative_observation_share NOT BETWEEN 0 AND 1

    OR individual_count_coverage NOT BETWEEN 0 AND 1

    OR ABS(
        detection_frequency
        - observation_days
            / NULLIF(active_observation_days, 0)
    ) > 0.000001

    OR ABS(
        relative_observation_share
        - observation_count
            / NULLIF(total_observations, 0)
    ) > 0.000001

    OR ABS(
        mean_individual_count
        - individual_count_sum
            / NULLIF(individual_count_valid_n, 0)
    ) > 0.000001

    OR ABS(
        individual_count_coverage
        - individual_count_valid_n
            / NULLIF(observation_count, 0)
    ) > 0.000001