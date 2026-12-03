{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        on_schema_change='fail',
        pre_hook="{{ delete_gbif_period() }}"
    )
}}

{% set gbif_source = source('gbif', 'observations') %}

WITH source_data AS (

    SELECT *
    FROM read_parquet(
        {{ gbif_source_paths() }},
        hive_partitioning = false
    )

),

renamed_and_cast AS (

    SELECT

        -- Identifiers
        NULLIF(TRIM(CAST(gbifID AS VARCHAR)), '') AS gbif_id,
        CAST(occurrenceID AS VARCHAR) AS occurrence_id,
        CAST(datasetKey AS VARCHAR) AS dataset_key,

        -- Taxonomy
        CAST(speciesKey AS BIGINT) AS species_key,
        CAST(taxonKey AS BIGINT) AS taxon_key,
        CAST(scientificName AS VARCHAR) AS scientific_name,
        CAST(species AS VARCHAR) AS species,
        CAST(taxonRank AS VARCHAR) AS taxon_rank,
        CAST(genus AS VARCHAR) AS genus,
        CAST(family AS VARCHAR) AS family,
        CAST("order" AS VARCHAR) AS taxonomic_order,
        CAST("class" AS VARCHAR) AS taxonomic_class,

        -- Temporal information
        CAST(eventDate AS VARCHAR) AS event_date,
        CAST(observation_date AS DATE) AS observation_date,
        CAST(lastInterpreted AS TIMESTAMPTZ) AS last_interpreted,

        -- Spatial information
        CAST(decimalLatitude AS DOUBLE) AS latitude,
        CAST(decimalLongitude AS DOUBLE) AS longitude,
        CAST(coordinateUncertaintyInMeters AS DOUBLE)
            AS coordinate_uncertainty_m,
        CAST(countryCode AS VARCHAR) AS country_code,
        CAST(stateProvince AS VARCHAR) AS state_province,
        CAST(locality AS VARCHAR) AS locality,
        CAST(elevation AS DOUBLE) AS elevation_m,

        -- Observation information
        CAST(individualCount AS BIGINT) AS individual_count_raw,
        CAST(recordedBy AS VARCHAR) AS recorded_by,
        CAST(identifiedBy AS VARCHAR) AS identified_by,
        CAST(basisOfRecord AS VARCHAR) AS basis_of_record,
        CAST(occurrenceStatus AS VARCHAR) AS occurrence_status,
        CAST(establishmentMeans AS VARCHAR) AS establishment_means,

        -- Source information
        CAST(collectionCode AS VARCHAR) AS collection_code,
        CAST(institutionCode AS VARCHAR) AS institution_code,
        CAST(catalogNumber AS VARCHAR) AS catalog_number,
        CAST(license AS VARCHAR) AS license,
        CAST(rightsHolder AS VARCHAR) AS rights_holder,
        issues,

        -- Pipeline metadata
        CAST(extraction_source AS VARCHAR) AS extraction_source,
        CAST(extracted_at AS TIMESTAMPTZ) AS extracted_at,
        CAST(download_key AS VARCHAR) AS download_key

    FROM source_data

),

quality_checks AS (

    SELECT
        *,

        CASE
            WHEN individual_count_raw < 0 THEN NULL
            ELSE individual_count_raw
        END AS individual_count,

        COALESCE(individual_count_raw < 0, FALSE)
            AS has_invalid_individual_count,

        CASE
            WHEN gbif_id IS NULL
                THEN 'missing_gbif_id'

            WHEN species_key IS NULL
                THEN 'missing_species_key'

            WHEN observation_date IS NULL
                THEN 'missing_observation_date'

            WHEN latitude IS NULL OR longitude IS NULL
                THEN 'missing_coordinates'

            WHEN NOT ISFINITE(latitude)
                OR NOT ISFINITE(longitude)
                OR latitude NOT BETWEEN -90 AND 90
                OR longitude NOT BETWEEN -180 AND 180
                THEN 'invalid_coordinates'

            WHEN coordinate_uncertainty_m < 0
                THEN 'invalid_coordinate_uncertainty'

            WHEN coordinate_uncertainty_m > 10000
                THEN 'coordinate_uncertainty_exceeded'

            ELSE NULL

        END AS base_rejection_reason

    FROM renamed_and_cast

),

ranked AS (

    SELECT
        *,

        COUNT(*) OVER (
            PARTITION BY gbif_id
        ) AS gbif_id_count,

        ROW_NUMBER() OVER (
            PARTITION BY gbif_id
            ORDER BY
                (base_rejection_reason IS NULL) DESC,
                last_interpreted DESC NULLS LAST,
                extracted_at DESC NULLS LAST
        ) AS duplicate_rank

    FROM quality_checks

),

classified AS (

    SELECT
        * EXCLUDE (base_rejection_reason),

        CASE
            WHEN base_rejection_reason IS NOT NULL
                THEN base_rejection_reason

            WHEN duplicate_rank > 1
                THEN 'duplicate_gbif_id'

            ELSE NULL

        END AS rejection_reason

    FROM ranked

)

SELECT
    *,
    rejection_reason IS NULL AS is_valid

FROM classified