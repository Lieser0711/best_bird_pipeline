SELECT
    observations.species_key,
    COUNT(*) AS observation_count

FROM {{ ref('stg_gbif__observations_valid') }} AS observations

LEFT JOIN {{ ref('dim_species') }} AS species
    ON observations.species_key = species.species_key

WHERE species.species_key IS NULL

GROUP BY observations.species_key