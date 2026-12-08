SELECT
    mart.*

FROM {{ ref('mart_region_species_daily') }} AS mart

INNER JOIN {{ ref('dim_date') }} AS dates
    ON mart.date_id = dates.date_id

WHERE
    mart.observation_date IS DISTINCT FROM dates.date

    OR mart.year IS DISTINCT FROM dates.year

    OR mart.month IS DISTINCT FROM dates.month

    OR mart.iso_year IS DISTINCT FROM dates.iso_year

    OR mart.iso_week IS DISTINCT FROM dates.iso_week

    OR mart.year_week IS DISTINCT FROM dates.year_week

    OR mart.week_start IS DISTINCT FROM dates.week_start