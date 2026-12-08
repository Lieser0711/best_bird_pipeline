SELECT *

FROM {{ ref('mart_region_species') }}

WHERE
    observation_count <= 0

    OR total_observations < observation_count

    OR individual_count_valid_n < 0

    OR individual_count_valid_n > observation_count

    OR total_individual_count_valid_n
        < individual_count_valid_n

    OR total_individual_count_valid_n
        > total_observations

    OR individual_count_sum < 0

    OR total_individual_count_sum < individual_count_sum

    OR mean_individual_count < 0

    OR individual_count_coverage NOT BETWEEN 0 AND 1

    OR relative_observation_share NOT BETWEEN 0 AND 1

    OR relative_individual_share NOT BETWEEN 0 AND 1

    OR observation_day_share NOT BETWEEN 0 AND 1

    OR active_day_detection_share NOT BETWEEN 0 AND 1

    OR observation_days < 1

    OR observation_days > active_observation_days

    OR active_observation_days > days_in_week

    OR days_in_week != 7