SELECT *

FROM {{ ref('mart_hotspots') }}

WHERE
    (
        total_individual_count_valid_n = 0

        AND (
            total_individual_count_sum IS NOT NULL
            OR individual_count_coverage != 0
        )
    )

    OR (
        total_individual_count_valid_n > 0
        AND total_individual_count_sum IS NULL
    )