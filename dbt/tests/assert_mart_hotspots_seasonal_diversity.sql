SELECT *

FROM {{ ref('mart_hotspots_seasonal') }}

WHERE
    NOT ISFINITE(shannon_diversity)

    OR shannon_diversity < -1e-9

    OR shannon_diversity > LN(unique_species) + 1e-9

    OR (
        unique_species = 1
        AND ABS(shannon_diversity) > 1e-9
    )

    OR (
        unique_species = 1
        AND species_evenness IS NOT NULL
    )

    OR (
        unique_species > 1
        AND (
            species_evenness IS NULL

            OR NOT ISFINITE(species_evenness)

            OR species_evenness < -1e-9

            OR species_evenness > 1 + 1e-9

            OR ABS(
                species_evenness
                - shannon_diversity
                    / NULLIF(LN(unique_species), 0)
            ) > 1e-9
        )
    )