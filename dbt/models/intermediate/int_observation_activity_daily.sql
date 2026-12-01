WITH species_daily AS (

    SELECT *
    FROM {{ ref('int_species_grid_daily') }}

),

aggregated AS (

    SELECT
        grid_id,
        date_id,

        SUM(observation_count)
            AS total_observations,

        COUNT(DISTINCT species_key)
            AS unique_species,

        SUM(individual_count_sum)
            AS individual_count_sum,

        SUM(individual_count_valid_n)
            AS individual_count_valid_n

    FROM species_daily

    GROUP BY
        grid_id,
        date_id

)

SELECT *
FROM aggregated