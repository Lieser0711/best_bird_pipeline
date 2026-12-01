WITH staging_count AS (

    SELECT COUNT(*) AS row_count
    FROM {{ ref('stg_gbif__observations') }}

),

valid_count AS (

    SELECT COUNT(*) AS row_count
    FROM {{ ref('stg_gbif__observations_valid') }}

),

rejected_count AS (

    SELECT COUNT(*) AS row_count
    FROM {{ ref('stg_gbif__observations_rejected') }}

)

SELECT
    staging_count.row_count AS staging_rows,
    valid_count.row_count AS valid_rows,
    rejected_count.row_count AS rejected_rows

FROM staging_count
CROSS JOIN valid_count
CROSS JOIN rejected_count

WHERE staging_count.row_count
    != valid_count.row_count + rejected_count.row_count