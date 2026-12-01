WITH source_data AS (

    SELECT *
    FROM {{ source('gbif', 'species') }}

),

standardized AS (

    SELECT
        CAST(species_key AS BIGINT) AS species_key,

        CAST(scientific_name AS VARCHAR)
            AS scientific_name,

        CAST(common_name_de AS VARCHAR)
            AS common_name_de,

        CAST(kingdom AS VARCHAR) AS kingdom,
        CAST(phylum AS VARCHAR) AS phylum,

        CAST(taxonomic_class AS VARCHAR)
            AS taxonomic_class,

        CAST(taxonomic_order AS VARCHAR)
            AS taxonomic_order,

        CAST(family AS VARCHAR) AS family,
        CAST(genus AS VARCHAR) AS genus,
        CAST(taxon_rank AS VARCHAR) AS taxon_rank,

        CAST(taxonomic_status AS VARCHAR)
            AS taxonomic_status,

        CAST(reference_extracted_at AS TIMESTAMPTZ)
            AS reference_extracted_at

    FROM source_data

)

SELECT *
FROM standardized