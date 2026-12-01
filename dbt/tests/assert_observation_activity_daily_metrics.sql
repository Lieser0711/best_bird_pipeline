SELECT *

FROM {{ ref('int_observation_activity_daily') }}

WHERE
    total_observations <= 0

    OR unique_species <= 0

    OR unique_species > total_observations

    OR individual_count_valid_n < 0

    OR individual_count_valid_n > total_observations

    OR individual_count_sum < 0

    OR (
        individual_count_valid_n = 0
        AND individual_count_sum IS NOT NULL
    )

    OR (
        individual_count_valid_n > 0
        AND individual_count_sum IS NULL
    )