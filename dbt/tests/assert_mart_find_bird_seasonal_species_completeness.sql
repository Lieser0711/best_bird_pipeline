WITH expected_species AS (

    SELECT COUNT(*) AS species_count

    FROM {{ ref('dim_species') }}

),

actual_species AS (

    SELECT
        grid_id,
        month,

        COUNT(DISTINCT species_key)
            AS species_count

    FROM {{ ref('mart_find_bird_seasonal') }}

    GROUP BY
        grid_id,
        month

)

SELECT
    actual.grid_id,
    actual.month,
    actual.species_count AS actual_species_count,
    expected.species_count AS expected_species_count

FROM actual_species AS actual

CROSS JOIN expected_species AS expected

WHERE actual.species_count != expected.species_count