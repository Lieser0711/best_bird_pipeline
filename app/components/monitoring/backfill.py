"""Visualize potential GBIF backfill and refresh candidates."""

import altair as alt
import pandas as pd
import streamlit as st
from services.monitoring.ingestion import (
    compare_ingestion_availability,
    load_ingestion_metadata,
)

STATUS_COLORS = {
    "Count matched": "#528263",
    "Refresh candidate": "#D6A34A",
    "Source count decreased": "#C87568",
    "Not ingested": "#B8BDB8",
    "Incomplete ingestion": "#91AABD",
    "Mixed configuration": "#9478AD",
}


def render_backfill_kpis(
    comparison: pd.DataFrame,
) -> None:
    """Render ingestion and refresh indicators."""

    status = comparison["status"]

    refresh_candidates = comparison.loc[status == "Refresh candidate"]

    additional_records = int(refresh_candidates["count_difference"].sum())

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Refresh candidates",
        int(status.eq("Refresh candidate").sum()),
    )

    col2.metric(
        "Potential additional records",
        f"{additional_records:,}",
        help=("Sum of positive count differences across refresh candidates."),
    )

    col3.metric(
        "Incomplete periods",
        int(status.eq("Incomplete ingestion").sum()),
    )

    col4.metric(
        "Not ingested",
        int(status.eq("Not ingested").sum()),
    )


def render_ingestion_status(
    comparison: pd.DataFrame,
) -> None:
    """Visualize ingestion status distribution."""

    st.markdown("#### Ingestion status")

    summary = comparison.groupby("status", as_index=False).agg(
        period_count=("period_start", "count")
    )

    chart = (
        alt.Chart(summary)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            x=alt.X(
                "period_count:Q",
                title="Number of observation periods",
            ),
            y=alt.Y(
                "status:N",
                title=None,
                sort="-x",
            ),
            color=alt.Color(
                "status:N",
                scale=alt.Scale(
                    domain=list(STATUS_COLORS),
                    range=list(STATUS_COLORS.values()),
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("status:N", title="Status"),
                alt.Tooltip(
                    "period_count:Q",
                    title="Periods",
                ),
            ],
        )
        .properties(height=220)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )


def render_availability_gap(
    comparison: pd.DataFrame,
    granularity: str,
) -> None:
    """Visualize differences between source and raw counts."""

    st.markdown("#### Source vs. ingested data")

    data = comparison.loc[comparison["count_difference"].notna()].copy()

    if data.empty:
        st.info("No fully ingested periods available for count comparison.")
        return

    date_format = "%b %Y" if granularity == "monthly" else "%d %b %Y"

    data["period_label"] = data["period_start"].dt.strftime(date_format)

    chart_data = data.melt(
        id_vars=["period_label", "period_start"],
        value_vars=[
            "available_count",
            "ingested_count",
        ],
        var_name="source",
        value_name="observation_count",
    )

    chart_data["source"] = chart_data["source"].map(
        {
            "available_count": "GBIF available",
            "ingested_count": "S3 ingested",
        }
    )

    chart = (
        alt.Chart(chart_data)
        .mark_bar()
        .encode(
            x=alt.X(
                "period_label:O",
                title="Observation period",
                sort=data["period_label"].tolist(),
                axis=alt.Axis(labelAngle=-45),
            ),
            xOffset="source:N",
            y=alt.Y(
                "observation_count:Q",
                title="Observations",
            ),
            color=alt.Color(
                "source:N",
                title="Data source",
                scale=alt.Scale(
                    domain=[
                        "GBIF available",
                        "S3 ingested",
                    ],
                    range=[
                        "#528263",
                        "#91AABD",
                    ],
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    "period_label:N",
                    title="Period",
                ),
                alt.Tooltip(
                    "source:N",
                    title="Source",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",d",
                ),
            ],
        )
        .properties(height=350)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )


def render_backfill_table(
    comparison: pd.DataFrame,
) -> None:
    """Display filterable ingestion comparison results."""

    st.markdown("#### Backfill and refresh candidates")

    selected_status = st.multiselect(
        "Ingestion status",
        options=list(STATUS_COLORS),
        default=[
            "Refresh candidate",
            "Source count decreased",
            "Incomplete ingestion",
            "Mixed configuration",
        ],
        key="backfill_status_filter",
    )

    data = comparison.loc[comparison["status"].isin(selected_status)].copy()

    data = data.sort_values(
        "count_difference",
        ascending=False,
        na_position="last",
    )

    if data.empty:
        st.info("No periods match the selected statuses.")
        return

    columns = [
        "period_start",
        "period_end",
        "status",
        "available_count",
        "ingested_count",
        "count_difference",
        "relative_difference",
        "ingested_days",
        "missing_days",
        "ingestion_coverage",
        "oldest_ingestion_at",
        "latest_ingestion_at",
    ]

    st.dataframe(
        data[columns],
        column_config={
            "period_start": st.column_config.DateColumn(
                "Period start",
                format="YYYY-MM-DD",
            ),
            "period_end": st.column_config.DateColumn(
                "Period end",
                format="YYYY-MM-DD",
            ),
            "status": "Status",
            "available_count": "GBIF available",
            "ingested_count": "S3 ingested",
            "count_difference": "Count difference",
            "relative_difference": st.column_config.NumberColumn(
                "Relative difference",
                format="percent",
            ),
            "ingested_days": "Ingested days",
            "missing_days": "Missing days",
            "ingestion_coverage": st.column_config.ProgressColumn(
                "Ingestion coverage",
                min_value=0,
                max_value=1,
                format="percent",
            ),
            "oldest_ingestion_at": "Oldest ingestion",
            "latest_ingestion_at": "Latest ingestion",
        },
        hide_index=True,
        use_container_width=True,
    )


def render_backfill(
    periods: pd.DataFrame,
    granularity: str,
) -> None:
    """Render source-to-ingestion comparison."""

    st.subheader("Backfill and refresh monitoring")

    st.caption(
        "Compare GBIF source availability with "
        "successfully ingested raw observation records."
    )

    metadata = load_ingestion_metadata()

    if metadata.empty:
        st.info("No ingestion metadata available.")
        return

    comparison = compare_ingestion_availability(
        metadata,
        periods,
    )

    if comparison.empty:
        st.info("No observation periods available.")
        return

    snapshot_date = periods["snapshot_date"].max()

    st.caption(
        f"Source snapshot: {snapshot_date:%Y-%m-%d}. "
        "Compared against the currently stored "
        "raw data partitions."
    )

    st.warning(
        "Count differences are indicative. "
        "Source and ingestion filter equivalence "
        "has not been verified automatically. "
        "Matching counts do not guarantee identical records."
    )

    render_backfill_kpis(comparison)

    st.divider()

    render_ingestion_status(comparison)

    st.divider()

    render_availability_gap(
        comparison,
        granularity,
    )

    st.divider()

    render_backfill_table(comparison)
