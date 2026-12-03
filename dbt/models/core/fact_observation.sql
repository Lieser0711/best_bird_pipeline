{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        on_schema_change='fail',
        pre_hook="{{ delete_gbif_period() }}"
    )
}}

WITH observations AS (

    SELECT
        gbif_id,
        species_key,
        observation_date,
        individual_count,
        latitude,
        longitude,
        coordinate_uncertainty_m,
        recorded_by,
        dataset_key,
        occurrence_id,
        basis_of_record,
        has_invalid_individual_count,
        last_interpreted,
        extraction_source,
        extracted_at,
        download_key

    FROM {{ ref('stg_gbif__observations_valid') }}

    {% if is_incremental() %}

    WHERE observation_date BETWEEN
            DATE '{{ var("gbif_start_date") }}'
            AND DATE '{{ var("gbif_end_date") }}'

    {% endif %}

),

projected_observations AS (

    SELECT
        *,

        ST_SetCRS(
            ST_Transform(
                ST_Point(longitude, latitude),
                'EPSG:4326',
                'EPSG:3035',
                always_xy := TRUE
            ),
            'EPSG:3035'
        ) AS observation_geometry

    FROM observations

),

grid_matches AS (

    SELECT
        observations.*,

        grid.grid_id,

        COUNT(grid.grid_id) OVER (
            PARTITION BY observations.gbif_id
        ) AS grid_match_count,

        ROW_NUMBER() OVER (
            PARTITION BY observations.gbif_id
            ORDER BY grid.grid_id NULLS LAST
        ) AS grid_match_rank

    FROM projected_observations AS observations

    LEFT JOIN {{ ref('dim_grid') }} AS grid
        ON ST_Covers(
            grid.geometry,
            observations.observation_geometry
        )

),

assigned_observations AS (

    SELECT
        * EXCLUDE (grid_match_rank),

        CASE
            WHEN grid_match_count = 0
                THEN 'unmatched'

            WHEN grid_match_count = 1
                THEN 'matched'

            ELSE 'multiple_matches'

        END AS grid_assignment_status

    FROM grid_matches

    WHERE grid_match_rank = 1

),

final AS (

    SELECT
        observations.gbif_id,

        species.species_key,
        dates.date_id,
        observations.grid_id,

        observations.observation_date,
        observations.individual_count,

        observations.latitude,
        observations.longitude,
        observations.coordinate_uncertainty_m,
        observations.observation_geometry,

        observations.grid_match_count,
        observations.grid_assignment_status,

        observations.recorded_by,
        observations.dataset_key,
        observations.occurrence_id,
        observations.basis_of_record,

        observations.has_invalid_individual_count,

        observations.last_interpreted,
        observations.extraction_source,
        observations.extracted_at,
        observations.download_key

    FROM assigned_observations AS observations

    LEFT JOIN {{ ref('dim_species') }} AS species
        ON observations.species_key = species.species_key

    LEFT JOIN {{ ref('dim_date') }} AS dates
        ON observations.observation_date = dates.date

)

SELECT *
FROM final