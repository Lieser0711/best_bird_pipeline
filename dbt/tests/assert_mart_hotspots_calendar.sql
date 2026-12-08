SELECT *

FROM {{ ref('mart_hotspots') }}

WHERE
    DAY(month_start) != 1

    OR year != YEAR(month_start)

    OR month != MONTH(month_start)

    OR year_month != STRFTIME(month_start, '%Y-%m')

    OR days_in_month != DAY(LAST_DAY(month_start))