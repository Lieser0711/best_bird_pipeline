SELECT *

FROM {{ ref('mart_hotspots') }}

WHERE
    NOT ISFINITE(shannon_diversity)

    OR shannon_diversity < -0.000001

    OR shannon_diversity
        > LN(unique_species) + 0.000001

    OR (
        unique_species = 1

        AND (
            ABS(shannon_diversity) > 0.000001
            OR species_evenness IS NOT NULL
        )
    )

    OR (
        unique_species > 1

        AND (
            species_evenness IS NULL

            OR NOT ISFINITE(species_evenness)

            OR species_evenness < -0.000001

            OR species_evenness > 1.000001

            OR ABS(
                species_evenness
                - shannon_diversity
                    / NULLIF(LN(unique_species), 0)
            ) > 0.000001
        )
    )