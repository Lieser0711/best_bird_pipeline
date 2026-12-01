WITH date_spine AS (

    SELECT
        CAST(generated_date AS DATE) AS date

    FROM GENERATE_SERIES(
        CAST('{{ var("date_dimension_start") }}' AS DATE),
        CAST('{{ var("date_dimension_end") }}' AS DATE),
        INTERVAL '1 day'
    ) AS dates(generated_date)

),

date_attributes AS (

    SELECT
        CAST(STRFTIME(date, '%Y%m%d') AS INTEGER)
            AS date_id,

        date,

        CAST(YEAR(date) AS INTEGER) AS year,
        CAST(QUARTER(date) AS INTEGER) AS quarter,

        CAST(MONTH(date) AS INTEGER) AS month,
        MONTHNAME(date) AS month_name,

        STRFTIME(date, '%Y-%m') AS year_month,
        CAST(DATE_TRUNC('month', date) AS DATE)
            AS month_start,

        CAST(DAY(date) AS INTEGER) AS day,
        CAST(DAYOFYEAR(date) AS INTEGER) AS day_of_year,

        CAST(ISODOW(date) AS INTEGER) AS day_of_week,
        DAYNAME(date) AS day_name,

        CAST(WEEK(date) AS INTEGER) AS iso_week,
        CAST(ISOYEAR(date) AS INTEGER) AS iso_year,

        STRFTIME(date, '%G-W%V') AS year_week,

        CAST(DATE_TRUNC('week', date) AS DATE)
            AS week_start,

        ISODOW(date) IN (6, 7) AS is_weekend,

        CASE
            WHEN MONTH(date) IN (12, 1, 2)
                THEN 'winter'

            WHEN MONTH(date) IN (3, 4, 5)
                THEN 'spring'

            WHEN MONTH(date) IN (6, 7, 8)
                THEN 'summer'

            ELSE 'autumn'

        END AS season

    FROM date_spine

)

SELECT *
FROM date_attributes