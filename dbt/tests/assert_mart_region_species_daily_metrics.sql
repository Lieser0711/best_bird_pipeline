SELECT *

FROM {{ ref('mart_region_species_daily') }}

WHERE
    observation_count <= 0

    OR individual_count_valid_n < 0

    OR individual_count_valid_n > observation_count

    OR individual_count_sum < 0

    OR (
        individual_count_valid_n = 0
        AND individual_count_sum IS NOT NULL
    )

    OR (
        individual_count_valid_n > 0
        AND individual_count_sum IS NULL
    )