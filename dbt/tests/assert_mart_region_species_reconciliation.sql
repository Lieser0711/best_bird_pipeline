WITH expected AS (

    SELECT
        fact.species_key,
        fact.grid_id,
        dates.week_start,

        COUNT(*) AS observation_count,

        SUM(fact.individual_count)
            AS individual_count_sum,

        COUNT(fact.individual_count)
            AS individual_count_valid_n,

        COUNT(DISTINCT fact.date_id)
            AS observation_days

    FROM {{ ref('fact_observation') }} AS fact

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON fact.date_id = dates.date_id

    WHERE fact.grid_id IS NOT NULL

    GROUP BY
        fact.species_key,
        fact.grid_id,
        dates.week_start

),

actual AS (

    SELECT
        species_key,
        grid_id,
        week_start,
        observation_count,
        individual_count_sum,
        individual_count_valid_n,
        observation_days

    FROM {{ ref('mart_region_species') }}

)

SELECT
    COALESCE(expected.species_key, actual.species_key)
        AS species_key,

    COALESCE(expected.grid_id, actual.grid_id)
        AS grid_id,

    COALESCE(expected.week_start, actual.week_start)
        AS week_start,

    expected.observation_count AS expected_count,
    actual.observation_count AS actual_count

FROM expected

FULL OUTER JOIN actual
    ON expected.species_key = actual.species_key
    AND expected.grid_id = actual.grid_id
    AND expected.week_start = actual.week_start

WHERE
    expected.observation_count
        IS DISTINCT FROM actual.observation_count

    OR expected.individual_count_sum
        IS DISTINCT FROM actual.individual_count_sum

    OR expected.individual_count_valid_n
        IS DISTINCT FROM actual.individual_count_valid_n

    OR expected.observation_days
        IS DISTINCT FROM actual.observation_days