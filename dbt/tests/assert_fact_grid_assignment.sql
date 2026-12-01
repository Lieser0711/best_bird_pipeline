SELECT
    gbif_id,
    grid_id,
    grid_match_count,
    grid_assignment_status

FROM {{ ref('fact_observation') }}

WHERE
    grid_match_count < 0

    OR (
        grid_match_count = 0
        AND (
            grid_id IS NOT NULL
            OR grid_assignment_status != 'unmatched'
        )
    )

    OR (
        grid_match_count = 1
        AND (
            grid_id IS NULL
            OR grid_assignment_status != 'matched'
        )
    )

    OR (
        grid_match_count > 1
        AND (
            grid_id IS NULL
            OR grid_assignment_status != 'multiple_matches'
        )
    )