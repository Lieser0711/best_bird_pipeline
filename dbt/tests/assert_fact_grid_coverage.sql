{{ config(severity='warn') }}

WITH summary AS (

    SELECT
        COUNT(*) AS total_observations,

        COUNT(*) FILTER (
            WHERE grid_id IS NULL
        ) AS unmatched_observations

    FROM {{ ref('fact_observation') }}

)

SELECT
    *,

    1.0 * unmatched_observations
        / NULLIF(total_observations, 0)
        AS unmatched_share

FROM summary

WHERE
    1.0 * unmatched_observations
        / NULLIF(total_observations, 0) > 0.01