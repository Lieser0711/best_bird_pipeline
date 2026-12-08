SELECT *

FROM {{ ref('mart_region_species') }}

WHERE
    ISODOW(week_start) != 1

    OR ISODOW(week_end) != 7

    OR DATE_DIFF('day', week_start, week_end) != 6

    OR iso_week != WEEK(week_start)

    OR iso_year != ISOYEAR(week_start)

    OR year_week != STRFTIME(week_start, '%G-W%V')