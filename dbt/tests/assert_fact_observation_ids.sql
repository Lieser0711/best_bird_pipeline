WITH staging AS (

    SELECT gbif_id
    FROM {{ ref('stg_gbif__observations_valid') }}

),

fact AS (

    SELECT gbif_id
    FROM {{ ref('fact_observation') }}

)

SELECT
    COALESCE(staging.gbif_id, fact.gbif_id) AS gbif_id

FROM staging

FULL OUTER JOIN fact
    ON staging.gbif_id = fact.gbif_id

WHERE staging.gbif_id IS NULL
    OR fact.gbif_id IS NULL