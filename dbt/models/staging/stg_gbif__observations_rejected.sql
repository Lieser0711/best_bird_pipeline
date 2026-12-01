{{ config(materialized='view') }}

SELECT *

FROM {{ ref('stg_gbif__observations') }}

WHERE NOT is_valid