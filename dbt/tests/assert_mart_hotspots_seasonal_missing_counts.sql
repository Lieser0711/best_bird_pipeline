SELECT *

FROM {{ ref('mart_hotspots_seasonal') }}

WHERE
    total_individual_count_valid_n < 0

    OR total_individual_count_valid_n > total_observations

    OR total_individual_count_sum < 0

    OR individual_count_coverage NOT BETWEEN 0 AND 1

    OR (
        total_individual_count_valid_n = 0
        AND total_individual_count_sum IS NOT NULL
    )

    OR (
        total_individual_count_valid_n > 0
        AND total_individual_count_sum IS NULL
    )

    OR ABS(
        individual_count_coverage
        - total_individual_count_valid_n
            / NULLIF(total_observations, 0)
    ) > 1e-9