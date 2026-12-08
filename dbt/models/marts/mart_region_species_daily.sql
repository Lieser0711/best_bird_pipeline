WITH species_daily AS (

    SELECT *
    FROM {{ ref('int_species_grid_daily') }}

),

species AS (

    SELECT *
    FROM {{ ref('dim_species') }}

),

dates AS (

    SELECT *
    FROM {{ ref('dim_date') }}

),

final AS (

    SELECT
        daily.species_key,
        species.scientific_name,
        species.common_name_de,

        daily.grid_id,

        daily.date_id,
        dates.date AS observation_date,
        dates.year,
        dates.month,
        dates.iso_year,
        dates.iso_week,
        dates.year_week,
        dates.week_start,

        daily.observation_count,
        daily.individual_count_sum,
        daily.individual_count_valid_n

    FROM species_daily AS daily

    INNER JOIN species
        ON daily.species_key = species.species_key

    INNER JOIN dates
        ON daily.date_id = dates.date_id

)

SELECT *
FROM final