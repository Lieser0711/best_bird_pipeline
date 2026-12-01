WITH fact AS (

    SELECT
        COUNT(*) AS observation_count,
        SUM(individual_count) AS individual_count_sum,
        COUNT(individual_count) AS individual_count_valid_n

    FROM {{ ref('fact_observation') }}

    WHERE grid_id IS NOT NULL

),

species_daily AS (

    SELECT
        COALESCE(SUM(observation_count), 0)
            AS observation_count,

        SUM(individual_count_sum)
            AS individual_count_sum,

        COALESCE(SUM(individual_count_valid_n), 0)
            AS individual_count_valid_n

    FROM {{ ref('int_species_grid_daily') }}

),

activity_daily AS (

    SELECT
        COALESCE(SUM(total_observations), 0)
            AS observation_count,

        SUM(individual_count_sum)
            AS individual_count_sum,

        COALESCE(SUM(individual_count_valid_n), 0)
            AS individual_count_valid_n

    FROM {{ ref('int_observation_activity_daily') }}

)

SELECT
    fact.observation_count AS fact_observations,
    species_daily.observation_count AS species_observations,
    activity_daily.observation_count AS activity_observations,

    fact.individual_count_sum AS fact_individuals,
    species_daily.individual_count_sum AS species_individuals,
    activity_daily.individual_count_sum AS activity_individuals,

    fact.individual_count_valid_n AS fact_valid_counts,
    species_daily.individual_count_valid_n AS species_valid_counts,
    activity_daily.individual_count_valid_n AS activity_valid_counts

FROM fact
CROSS JOIN species_daily
CROSS JOIN activity_daily

WHERE
    fact.observation_count
        IS DISTINCT FROM species_daily.observation_count

    OR fact.observation_count
        IS DISTINCT FROM activity_daily.observation_count

    OR fact.individual_count_sum
        IS DISTINCT FROM species_daily.individual_count_sum

    OR fact.individual_count_sum
        IS DISTINCT FROM activity_daily.individual_count_sum

    OR fact.individual_count_valid_n
        IS DISTINCT FROM species_daily.individual_count_valid_n

    OR fact.individual_count_valid_n
        IS DISTINCT FROM activity_daily.individual_count_valid_n