SELECT *

FROM {{ ref('mart_hotspots') }}

WHERE
    unique_species < 1

    OR unique_species > total_observations

    OR unique_species > (
        SELECT COUNT(*)
        FROM {{ ref('dim_species') }}
    )

    OR avg_daily_species_richness < 1

    OR avg_daily_species_richness
        > max_daily_species_richness

    OR max_daily_species_richness > unique_species

    OR total_observations < 1

    OR active_observation_days < 1

    OR active_observation_days > days_in_month

    OR active_observation_days > total_observations

    OR observation_activity_share NOT BETWEEN 0 AND 1

    OR mean_daily_observations < 1

    OR total_individual_count_sum < 0

    OR total_individual_count_valid_n < 0

    OR total_individual_count_valid_n > total_observations

    OR individual_count_coverage NOT BETWEEN 0 AND 1

    OR ABS(
        observation_activity_share
        - active_observation_days / days_in_month
    ) > 0.000001

    OR ABS(
        mean_daily_observations
        - total_observations / active_observation_days
    ) > 0.000001

    OR ABS(
        individual_count_coverage
        - total_individual_count_valid_n / total_observations
    ) > 0.000001