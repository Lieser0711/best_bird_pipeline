WITH date_summary AS (

    SELECT
        MIN(date) AS first_date,
        MAX(date) AS last_date,
        COUNT(*) AS actual_days,
        COUNT(DISTINCT date) AS unique_days

    FROM {{ ref('dim_date') }}

),

expected AS (

    SELECT
        CAST('{{ var("date_dimension_start") }}' AS DATE)
            AS expected_start,

        CAST('{{ var("date_dimension_end") }}' AS DATE)
            AS expected_end

)

SELECT
    date_summary.*,

    expected_start,
    expected_end,

    DATE_DIFF(
        'day',
        expected_start,
        expected_end
    ) + 1 AS expected_days

FROM date_summary
CROSS JOIN expected

WHERE
    first_date IS DISTINCT FROM expected_start

    OR last_date IS DISTINCT FROM expected_end

    OR actual_days != unique_days

    OR unique_days != DATE_DIFF(
        'day',
        expected_start,
        expected_end
    ) + 1