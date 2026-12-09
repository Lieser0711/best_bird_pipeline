"""Reusable analytical table components."""

import geopandas as gpd
import pandas as pd
import streamlit as st
from components.metric_config import HOTSPOT_METRICS


def render_find_bird_ranking(
    metrics: pd.DataFrame,
    grids: gpd.GeoDataFrame,
) -> None:
    """Render promising grid cells for the selected bird species."""

    st.subheader("Promising observation areas")

    if metrics.empty:
        st.info("No observation data available.")
        return

    max_active_days = int(metrics["active_observation_days"].max())

    if max_active_days < 1:
        st.info("No active observation days available.")
        return

    col1, col2 = st.columns(2)

    with col1:
        min_active_days = st.number_input(
            "Minimum active observation days",
            min_value=1,
            max_value=max_active_days,
            value=min(10, max_active_days),
            step=1,
            help=(
                "Exclude grid cells with insufficient historical observation activity."
            ),
        )

    with col2:
        top_n = st.selectbox(
            "Number of results",
            options=[10, 20, 50, 100],
            index=1,
        )

    ranking = metrics.loc[
        (metrics["active_observation_days"] >= min_active_days)
        & (metrics["observation_count"] > 0)
    ].copy()

    if ranking.empty:
        st.info("No observation areas match the selected criteria.")
        return

    ranking = ranking.merge(
        grids[
            [
                "grid_id",
                "district_name",
                "municipality_name",
                "state_name",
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
    )

    eligible_grids = len(ranking)

    ranking = ranking.head(top_n).reset_index(drop=True)

    ranking.index = ranking.index + 1
    ranking.index.name = "Rank"

    ranking["detection_frequency_pct"] = ranking["detection_frequency"] * 100

    st.caption(f"Showing {len(ranking):,} of {eligible_grids:,} eligible grid cells.")

    st.dataframe(
        ranking[
            [
                "district_name",
                "municipality_name",
                "state_name",
                "detection_frequency_pct",
                "observation_count",
                "active_observation_days",
                "mean_individual_count",
                "years_with_observations",
            ]
        ],
        column_config={
            "district_name": st.column_config.TextColumn(
                "District",
            ),
            "municipality_name": st.column_config.TextColumn(
                "Main municipality",
            ),
            "state_name": st.column_config.TextColumn(
                "Federal state",
            ),
            "detection_frequency_pct": (
                st.column_config.ProgressColumn(
                    "Detection frequency",
                    min_value=0,
                    max_value=100,
                    format="%.1f%%",
                )
            ),
            "observation_count": st.column_config.NumberColumn(
                "Observations",
                format="%d",
            ),
            "active_observation_days": (
                st.column_config.NumberColumn(
                    "Active days",
                    format="%d",
                )
            ),
            "mean_individual_count": (
                st.column_config.NumberColumn(
                    "Mean individuals",
                    format="%.1f",
                )
            ),
            "years_with_observations": (
                st.column_config.NumberColumn(
                    "Active years",
                    format="%d",
                )
            ),
        },
        use_container_width=True,
    )

    st.caption(
        "Each row represents a 10 × 10 km grid cell. "
        "Administrative names describe the dominant "
        "administrative areas within the cell."
    )


def render_top_observation_areas(
    ranking: pd.DataFrame,
    top_n: int = 5,
) -> None:
    """Render a compact ranking of promising observation areas."""

    st.markdown("#### Top observation areas")

    if ranking.empty:
        st.info("No areas match the selected criteria.")
        return

    for row in ranking.head(top_n).itertuples(index=False):
        district = row.district_name if pd.notna(row.district_name) else row.grid_id

        municipality = (
            row.municipality_name if pd.notna(row.municipality_name) else "Not assigned"
        )

        state = row.state_name if pd.notna(row.state_name) else "Not assigned"

        with st.container(border=True):
            left, right = st.columns([3, 1])

            with left:
                st.markdown(f"**{row.rank}. {district}**")

                st.caption(f"{municipality} · {state}")

            with right:
                st.markdown(f"**{row.detection_frequency:.0%}**")

            st.progress(float(row.detection_frequency))

            st.caption(
                f"{row.active_observation_days:.0f} active days"
                f" · {row.observation_count:,.0f} reports"
            )


def render_regional_species_table(
    metrics: pd.DataFrame,
) -> None:
    """Render a compact overview of regional species metrics."""

    st.subheader("Species details")

    show_all_species = st.checkbox(
        "Include species without reports",
        value=False,
        key="region_show_all_species",
    )

    data = metrics.copy()

    if not show_all_species:
        data = data.loc[data["observation_count"].gt(0)]

    data = (
        data[
            [
                "common_name_de",
                "detection_frequency",
                "mean_individual_count",
                "observation_count",
            ]
        ]
        .sort_values(
            ["detection_frequency", "observation_count"],
            ascending=False,
            na_position="last",
        )
        .copy()
    )

    if data.empty:
        st.info(
            "No species reports are available "
            "for the selected region and calendar week."
        )
        return

    # Convert proportions to percentages for display.
    data["detection_frequency"] *= 100

    st.dataframe(
        data,
        column_config={
            "common_name_de": st.column_config.TextColumn(
                "Species",
                width="medium",
            ),
            "detection_frequency": st.column_config.ProgressColumn(
                "Detection frequency",
                min_value=0,
                max_value=100,
                format="%.1f%%",
                help=(
                    "Percentage of active observation days "
                    "with reports of this species."
                ),
            ),
            "mean_individual_count": st.column_config.NumberColumn(
                "Mean individuals",
                format="%.1f",
                help=(
                    "Mean number of individuals per record "
                    "with a valid individual count."
                ),
            ),
            "observation_count": st.column_config.NumberColumn(
                "Observation reports",
                format="%d",
                help=(
                    "Total number of observation records for this species "
                    "within the selected region and calendar week "
                    "across the historical reference years."
                ),
            ),
        },
        hide_index=True,
        use_container_width=True,
    )


def render_regional_species_overview(
    metrics: pd.DataFrame,
) -> None:
    """Display historically reported species in a compact overview."""

    st.subheader("Birds in this region")

    observed_species = (
        metrics.loc[metrics["observation_count"] > 0]
        .sort_values(
            ["detection_frequency", "observation_count"],
            ascending=False,
        )
        .copy()
    )

    if observed_species.empty:
        st.info(
            "No historical observations are available "
            "for the selected region and calendar week."
        )
        return

    st.caption(
        f"{len(observed_species)} of {len(metrics)} "
        "selected species historically reported."
    )

    for _, bird in observed_species.iterrows():
        name_column, frequency_column = st.columns([3, 1])

        name_column.markdown(f"**{bird['common_name_de']}**")

        frequency = bird["detection_frequency"]

        frequency_column.markdown(
            f"**{frequency:.1%}**" if pd.notna(frequency) else "N/A"
        )

        if pd.notna(frequency):
            st.progress(float(frequency))

        mean_individuals = bird["mean_individual_count"]

        mean_label = f"{mean_individuals:.1f}" if pd.notna(mean_individuals) else "N/A"

        st.caption(f"Mean individuals per report: {mean_label}")


def render_top_hotspots(
    ranking: pd.DataFrame,
    selected_metric: str,
    top_n: int = 5,
) -> None:
    """Render a compact overview of the highest-ranked hotspots."""

    st.subheader(f"Top {top_n} hotspots")

    if ranking.empty:
        st.info(
            "No hotspots are available for the selected metric and activity threshold."
        )
        return

    metric_label = HOTSPOT_METRICS[selected_metric]["label"]

    st.caption(f"Ranked by {metric_label.lower()}")

    integer_metrics = {
        "unique_species",
        "max_daily_species_richness",
        "active_observation_days",
    }

    for _, hotspot in ranking.head(top_n).iterrows():
        rank = int(hotspot["rank"])

        district = (
            str(hotspot["district_name"])
            if pd.notna(hotspot["district_name"])
            else "Unassigned area"
        )

        municipality = (
            str(hotspot["municipality_name"])
            if pd.notna(hotspot["municipality_name"])
            else None
        )

        state = str(hotspot["state_name"]) if pd.notna(hotspot["state_name"]) else None

        location = " · ".join(
            value for value in [municipality, state] if value is not None
        )

        metric_value = hotspot[selected_metric]

        metric_display = (
            f"{int(metric_value):,}"
            if selected_metric in integer_metrics
            else f"{metric_value:.2f}"
        )

        evenness = hotspot["species_evenness"]

        evenness_display = f"{evenness:.2f}" if pd.notna(evenness) else "N/A"

        with st.container(border=True):
            st.markdown(f"**#{rank} · {district}**")

            if location:
                st.caption(location)

            st.metric(
                metric_label,
                metric_display,
            )

            st.caption(
                f"Daily richness: "
                f"{hotspot['avg_daily_species_richness']:.2f}"
                f" · Evenness: {evenness_display}"
            )

            st.caption(
                f"{int(hotspot['unique_species'])} species"
                f" · {int(hotspot['active_observation_days'])} active days"
                f" · {int(hotspot['total_observations']):,} reports"
            )
