"""Ranking logic for analytical observation areas."""

import geopandas as gpd
import pandas as pd


def rank_observation_areas(
    metrics: pd.DataFrame,
    grids: gpd.GeoDataFrame,
    min_active_days: int,
) -> pd.DataFrame:
    """Rank grid cells by historical detection frequency."""

    ranking = metrics.loc[
        (metrics["active_observation_days"] >= min_active_days)
        & (metrics["observation_count"] > 0)
    ].copy()

    ranking = ranking.merge(
        grids[
            [
                "grid_id",
                "district_name",
                "municipality_name",
                "state_name",
                "centroid_latitude",
                "centroid_longitude",
            ]
        ],
        on="grid_id",
        how="left",
        validate="one_to_one",
    )

    ranking = ranking.sort_values(
        by=[
            "detection_frequency",
            "active_observation_days",
            "observation_count",
            "grid_id",
        ],
        ascending=[False, False, False, True],
    ).reset_index(drop=True)

    ranking["rank"] = ranking.index + 1

    return ranking


def rank_hotspots(
    metrics: pd.DataFrame,
    grids: gpd.GeoDataFrame,
    selected_metric: str,
    min_active_days: int,
) -> pd.DataFrame:
    """Rank hotspots by the selected metric and observation activity."""

    # Filter eligible grids with valid metric values
    eligible = metrics.loc[
        (metrics["active_observation_days"] >= min_active_days)
        & metrics[selected_metric].notna()
    ].copy()

    # Add administrative information
    grid_details = grids[
        [
            "grid_id",
            "state_name",
            "district_name",
            "district_type",
            "municipality_name",
        ]
    ].copy()

    ranking = eligible.merge(
        grid_details,
        on="grid_id",
        how="left",
        validate="one_to_one",
    )

    # Define ranking criteria
    sort_columns = list(
        dict.fromkeys(
            [
                selected_metric,
                "active_observation_days",
                "total_observations",
                "grid_id",
            ]
        )
    )

    ascending = [column == "grid_id" for column in sort_columns]

    ranking = ranking.sort_values(
        sort_columns,
        ascending=ascending,
    ).reset_index(drop=True)

    # Assign ranks
    ranking.insert(
        0,
        "rank",
        range(1, len(ranking) + 1),
    )

    return ranking
