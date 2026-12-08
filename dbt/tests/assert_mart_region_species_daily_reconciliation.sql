WITH expected AS (

    SELECT
        species_key,
        grid_id,
        date_id,
        observation_count,
        individual_count_sum,
        individual_count_valid_n

    FROM {{ ref('int_species_grid_daily') }}

),

actual AS (

    SELECT
        species_key,
        grid_id,
        date_id,
        observation_count,
        individual_count_sum,
        individual_count_valid_n

    FROM {{ ref('mart_region_species_daily') }}

),

missing_rows AS (

    SELECT * FROM expected
    EXCEPT ALL
    SELECT * FROM actual

),

unexpected_rows AS (

    SELECT * FROM actual
    EXCEPT ALL
    SELECT * FROM expected

)

SELECT
    'missing_row' AS error_type,
    *

FROM missing_rows

UNION ALL

SELECT
    'unexpected_row' AS error_type,
    *

FROM unexpected_rows