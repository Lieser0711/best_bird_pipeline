WITH observations AS (

    SELECT
        species_key,
        grid_id,
        date_id,
        individual_count

    FROM {{ ref('fact_observation') }}

    WHERE grid_id IS NOT NULL

),

aggregated AS (

    SELECT
        species_key,
        grid_id,
        date_id,

        COUNT(*) AS observation_count,

        SUM(individual_count)
            AS individual_count_sum,

        COUNT(individual_count)
            AS individual_count_valid_n

    FROM observations

    GROUP BY
        species_key,
        grid_id,
        date_id

)

SELECT *
FROM aggregated