SELECT
    species_key,
    scientific_name,
    common_name_de,
    kingdom,
    phylum,
    taxonomic_class,
    taxonomic_order,
    family,
    genus,
    taxon_rank,
    taxonomic_status,
    reference_extracted_at

FROM {{ ref('stg_gbif__species') }}