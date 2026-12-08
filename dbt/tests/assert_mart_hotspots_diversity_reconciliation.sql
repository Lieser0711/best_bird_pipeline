WITH species_counts AS (

    SELECT
        fact.grid_id,
        dates.month_start,
        fact.species_key,

        COUNT(*) AS observation_count

    FROM {{ ref('fact_observation') }} AS fact

    INNER JOIN {{ ref('dim_date') }} AS dates
        ON fact.date_id = dates.date_id

    WHERE fact.grid_id IS NOT NULL

    GROUP BY
        fact.grid_id,
        dates.month_start,
        fact.species_key

),

expected_shannon AS (

    SELECT
        grid_id,
        month_start,

        COUNT(*) AS unique_species,

        LN(SUM(observation_count))
        - SUM(
            observation_count * LN(observation_count)
        ) / SUM(observation_count)
            AS shannon_diversity

    FROM species_counts

    GROUP BY
        grid_id,
        month_start

),

expected AS (

    SELECT
        *,

        CASE
            WHEN unique_species > 1

            THEN shannon_diversity
                / LN(unique_species)

            ELSE NULL

        END AS species_evenness

    FROM expected_shannon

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

    expected.shannon_diversity AS expected_shannon,
    actual.shannon_diversity AS actual_shannon,

    expected.species_evenness AS expected_evenness,
    actual.species_evenness AS actual_evenness

FROM expected

FULL OUTER JOIN actual
    ON expected.grid_id = actual.grid_id
    AND expected.month_start = actual.month_start

WHERE
    expected.grid_id IS NULL

    OR actual.grid_id IS NULL

    OR actual.shannon_diversity IS NULL

    OR ABS(
        expected.shannon_diversity
        - actual.shannon_diversity
    ) > 0.000001

    OR (
        (expected.species_evenness IS NULL)
        != (actual.species_evenness IS NULL)
    )

    OR ABS(
        expected.species_evenness
        - actual.species_evenness
    ) > 0.000001