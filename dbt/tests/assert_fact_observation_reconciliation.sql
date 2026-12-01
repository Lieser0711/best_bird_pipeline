WITH staging AS (

    SELECT COUNT(*) AS observation_count

    FROM {{ ref('stg_gbif__observations_valid') }}

),

fact AS (

    SELECT COUNT(*) AS observation_count

    FROM {{ ref('fact_observation') }}

)

SELECT
    staging.observation_count AS staging_count,
    fact.observation_count AS fact_count

FROM staging
CROSS JOIN fact

WHERE staging.observation_count
    != fact.observation_count