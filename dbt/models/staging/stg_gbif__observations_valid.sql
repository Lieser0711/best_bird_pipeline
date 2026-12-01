{{ config(materialized='view') }}

SELECT
    * EXCLUDE (
        individual_count_raw,
        gbif_id_count,
        duplicate_rank,
        rejection_reason,
        is_valid
    )

FROM {{ ref('stg_gbif__observations') }}

WHERE is_valid