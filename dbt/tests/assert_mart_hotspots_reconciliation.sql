WITH fact_daily AS (

    SELECT
        fact.grid_id,
        dates.month_start,
        fact.date_id,

        COUNT(*) AS observation_count,

        COUNT(DISTINCT fact.species_key)
            AS daily_species_richness,

        SUM(fact.individual_count)
            AS individual_count_sum,

        COUNT(fact.individual_count)
            AS individual_count_valid_n

    FROM {{ ref('fact_observation') }} AS fact

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON fact.date_id = dates.date_id

    WHERE fact.grid_id IS NOT NULL

    GROUP BY
        fact.grid_id,
        dates.month_start,
        fact.date_id

),

expected_activity AS (

    SELECT
        grid_id,
        month_start,

        SUM(observation_count)
            AS total_observations,

        COUNT(*) AS active_observation_days,

        AVG(daily_species_richness)
            AS avg_daily_species_richness,

        MAX(daily_species_richness)
            AS max_daily_species_richness,

        SUM(individual_count_sum)
            AS total_individual_count_sum,

        SUM(individual_count_valid_n)
            AS total_individual_count_valid_n

    FROM fact_daily

    GROUP BY
        grid_id,
        month_start

),

expected_richness AS (

    SELECT
        fact.grid_id,
        dates.month_start,

        COUNT(DISTINCT fact.species_key)
            AS unique_species

    FROM {{ ref('fact_observation') }} AS fact

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON fact.date_id = dates.date_id

    WHERE fact.grid_id IS NOT NULL

    GROUP BY
        fact.grid_id,
        dates.month_start

),

expected AS (

    SELECT
        activity.*,
        richness.unique_species

    FROM expected_activity AS activity

    INNER JOIN expected_richness AS richness
        ON activity.grid_id = richness.grid_id
        AND activity.month_start = richness.month_start

),

actual AS (

    SELECT *
    FROM {{ ref('mart_hotspots') }}

)

SELECT
    COALESCE(expected.grid_id, actual.grid_id)
        AS grid_id,

    COALESCE(expected.month_start, actual.month_start)
        AS month_start,

    expected.total_observations AS expected_observations,
    actual.total_observations AS actual_observations,

    expected.unique_species AS expected_species,
    actual.unique_species AS actual_species

FROM expected

FULL OUTER JOIN actual
    ON expected.grid_id = actual.grid_id
    AND expected.month_start = actual.month_start

WHERE
    expected.total_observations
        IS DISTINCT FROM actual.total_observations

    OR expected.unique_species
        IS DISTINCT FROM actual.unique_species

    OR expected.active_observation_days
        IS DISTINCT FROM actual.active_observation_days

    OR expected.max_daily_species_richness
        IS DISTINCT FROM actual.max_daily_species_richness

    OR expected.total_individual_count_sum
        IS DISTINCT FROM actual.total_individual_count_sum

    OR expected.total_individual_count_valid_n
        IS DISTINCT FROM actual.total_individual_count_valid_n

    OR ABS(
        expected.avg_daily_species_richness
        - actual.avg_daily_species_richness
    ) > 0.000001