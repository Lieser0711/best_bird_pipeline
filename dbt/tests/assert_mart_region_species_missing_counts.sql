SELECT *

FROM {{ ref('mart_region_species') }}

WHERE
    (
        individual_count_valid_n = 0

        AND (
            individual_count_sum IS NOT NULL
            OR mean_individual_count IS NOT NULL
            OR relative_individual_share IS NOT NULL
            OR individual_count_coverage != 0
        )
    )

    OR (
        individual_count_valid_n > 0

        AND (
            individual_count_sum IS NULL
            OR mean_individual_count IS NULL
        )
    )

    OR (
        total_individual_count_valid_n = 0
        AND total_individual_count_sum IS NOT NULL
    )

    OR (
        total_individual_count_valid_n > 0
        AND total_individual_count_sum IS NULL
    )

    OR (
        COALESCE(total_individual_count_sum, 0) = 0
        AND relative_individual_share IS NOT NULL
    )