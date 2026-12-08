SELECT *

FROM {{ ref('mart_find_bird_seasonal') }}

WHERE
    reference_start_date
        != DATE '{{ var("historical_reference_start") }}'

    OR reference_end_date
        != DATE '{{ var("historical_reference_end") }}'

    OR reference_start_date > reference_end_date

    OR reference_years != (
        YEAR(reference_end_date)
        - YEAR(reference_start_date)
        + 1
    )

    OR years_with_observations > reference_years

    OR years_with_detections > reference_years