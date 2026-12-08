WITH species_count AS (

    SELECT COUNT(*) AS total_species
    FROM {{ ref('dim_species') }}

)

SELECT mart.*

FROM {{ ref('mart_hotspots_seasonal') }} AS mart

CROSS JOIN species_count AS species

WHERE
    month NOT BETWEEN 1 AND 12

    OR unique_species NOT BETWEEN 1 AND species.total_species

    OR active_observation_days <= 0

    OR total_observations < active_observation_days

    OR avg_daily_species_richness < 1

    OR avg_daily_species_richness
        > max_daily_species_richness

    OR max_daily_species_richness > unique_species

    OR daily_species_richness_sum < active_observation_days

    OR daily_species_richness_sum > total_observations

    OR ABS(
        avg_daily_species_richness
        - daily_species_richness_sum
            / NULLIF(active_observation_days, 0)
    ) > 1e-9

    OR ABS(
        mean_daily_observations
        - total_observations
            / NULLIF(active_observation_days, 0)
    ) > 1e-9