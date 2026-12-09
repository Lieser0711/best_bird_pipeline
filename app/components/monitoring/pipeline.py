"""Render pipeline status and ingestion monitoring."""

import calendar
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st
from services.monitoring.ingestion import (
    load_ingestion_metadata,
)
from services.monitoring.pipeline import (
    PARTITION_STATUSES,
    build_partition_status,
    calculate_monthly_partition_status,
    calculate_pipeline_summary,
)

REFERENCE_START = date(2021, 1, 1)
REFERENCE_END = date(2025, 12, 31)

MONTH_LABELS = list(calendar.month_abbr)[1:]

STATUS_COLORS = {
    "Success": "#528263",
    "Missing": "#B8BDB8",
    "Missing data file": "#C87568",
    "In progress": "#91AABD",
    "Failed": "#B85450",
    "Invalid metadata": "#D6A34A",
    "Unknown status": "#9478AD",
}


def render_pipeline_summary(summary: dict) -> None:
    """Render ingestion status summary metrics."""

    st.subheader("Ingestion overview")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Expected partitions",
        f"{summary['expected_days']:,}",
    )

    col2.metric(
        "Successful partitions",
        f"{summary['successful_days']:,}",
    )

    col3.metric(
        "Problematic partitions",
        f"{summary['problematic_days']:,}",
    )

    completeness = summary["ingestion_completeness"]

    col4.metric(
        "Ingestion completeness",
        f"{completeness:.2%}" if completeness is not None else "—",
        help=("Successful daily partitions divided by all expected daily partitions."),
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Raw observation records",
        f"{summary['total_raw_records']:,}",
    )

    col2.metric(
        "Empty partitions",
        f"{summary['empty_partitions']:,}",
        help=("Successfully ingested partitions containing zero observation records."),
    )

    last_ingestion = summary["last_successful_ingestion"]
    latest_date = summary["latest_ingested_date"]

    col3.metric(
        "Last successful ingestion",
        last_ingestion.strftime("%Y-%m-%d") if pd.notna(last_ingestion) else "—",
    )

    col4.metric(
        "Latest ingested date",
        latest_date.strftime("%Y-%m-%d") if pd.notna(latest_date) else "—",
    )


def render_partition_heatmap(
    monthly: pd.DataFrame,
) -> None:
    """Visualize monthly ingestion completeness."""

    st.subheader("Ingestion completeness by month")

    data = monthly.copy()

    data["month_label"] = data["month"].map(dict(enumerate(MONTH_LABELS, start=1)))

    data["coverage_label"] = data["ingestion_completeness"].map(
        lambda value: f"{value:.0%}"
    )

    base = alt.Chart(data).encode(
        x=alt.X(
            "month_label:O",
            title=None,
            sort=MONTH_LABELS,
            axis=alt.Axis(labelAngle=0),
        ),
        y=alt.Y(
            "year:O",
            title=None,
            sort="ascending",
        ),
    )

    heatmap = base.mark_rect(cornerRadius=3).encode(
        color=alt.Color(
            "status:N",
            scale=alt.Scale(
                domain=[
                    "Complete",
                    "Incomplete",
                    "No successful ingestion",
                ],
                range=[
                    "#528263",
                    "#D6A34A",
                    "#B8BDB8",
                ],
            ),
            title="Ingestion status",
        ),
        tooltip=[
            alt.Tooltip("year:O", title="Year"),
            alt.Tooltip(
                "month_label:N",
                title="Month",
            ),
            alt.Tooltip(
                "expected_days:Q",
                title="Expected days",
            ),
            alt.Tooltip(
                "successful_days:Q",
                title="Successful days",
            ),
            alt.Tooltip(
                "problematic_days:Q",
                title="Problematic days",
            ),
            alt.Tooltip(
                "ingestion_completeness:Q",
                title="Completeness",
                format=".2%",
            ),
        ],
    )

    labels = base.mark_text(fontSize=12).encode(
        text="coverage_label:N",
        color=alt.condition(
            alt.datum.status == "Complete",
            alt.value("white"),
            alt.value("#333333"),
        ),
    )

    chart = (heatmap + labels).properties(
        height=max(
            180,
            data["year"].nunique() * 45,
        )
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "Completeness refers to successful daily raw "
        "partitions, including partitions with zero records."
    )


def render_partition_distribution(
    partitions: pd.DataFrame,
) -> None:
    """Visualize daily partition status distribution."""

    st.subheader("Partition status distribution")

    data = partitions.groupby(
        "partition_status",
        as_index=False,
    ).agg(partition_count=("observation_date", "count"))

    data["partition_share"] = data["partition_count"] / len(partitions)

    chart = (
        alt.Chart(data)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            x=alt.X(
                "partition_count:Q",
                title="Number of daily partitions",
            ),
            y=alt.Y(
                "partition_status:N",
                title=None,
                sort="-x",
            ),
            color=alt.Color(
                "partition_status:N",
                scale=alt.Scale(
                    domain=list(STATUS_COLORS),
                    range=list(STATUS_COLORS.values()),
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip(
                    "partition_status:N",
                    title="Status",
                ),
                alt.Tooltip(
                    "partition_count:Q",
                    title="Partitions",
                ),
                alt.Tooltip(
                    "partition_share:Q",
                    title="Share",
                    format=".2%",
                ),
            ],
        )
        .properties(height=max(100, len(data) * 35))
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )


def render_partition_details(
    partitions: pd.DataFrame,
) -> None:
    """Display filterable daily ingestion details."""

    st.subheader("Daily partition details")

    selected_status = st.multiselect(
        "Partition status",
        options=PARTITION_STATUSES,
        default=[status for status in PARTITION_STATUSES if status != "Success"],
        key="pipeline_partition_status",
    )

    data = partitions.loc[partitions["partition_status"].isin(selected_status)].copy()

    if data.empty:
        st.info("No partitions match the selected statuses.")
        return

    data = data.sort_values("observation_date")

    columns = [
        "observation_date",
        "partition_status",
        "observation_count",
        "extraction_source",
        "completed_at",
        "data_exists",
        "download_key",
        "config_hash",
    ]

    st.dataframe(
        data[columns],
        column_config={
            "observation_date": (
                st.column_config.DateColumn(
                    "Observation date",
                    format="YYYY-MM-DD",
                )
            ),
            "partition_status": "Status",
            "observation_count": (
                st.column_config.NumberColumn(
                    "Records",
                    format="%d",
                )
            ),
            "extraction_source": "Extraction method",
            "completed_at": "Completed at",
            "data_exists": (st.column_config.CheckboxColumn("Data file exists")),
            "download_key": "GBIF download key",
            "config_hash": "Configuration hash",
        },
        hide_index=True,
        use_container_width=True,
    )

    st.caption(f"{len(data):,} of {len(partitions):,} daily partitions displayed.")


def render_pipeline_status() -> None:
    """Render the pipeline status dashboard."""

    st.header("Pipeline status")

    st.caption(
        "Monitor raw data ingestion completeness "
        "and identify problematic daily partitions."
    )

    col1, col2 = st.columns(2)

    start_date = col1.date_input(
        "Expected period start",
        value=REFERENCE_START,
        max_value=date.today() - timedelta(days=1),
        key="pipeline_start_date",
    )

    end_date = col2.date_input(
        "Expected period end",
        value=REFERENCE_END,
        max_value=date.today() - timedelta(days=1),
        key="pipeline_end_date",
    )

    if start_date > end_date:
        st.error("Start date must not be after end date.")
        return

    if not st.checkbox(
        "Load ingestion status",
        key="pipeline_load_status",
        help=("Loading ingestion metadata from S3 may take several minutes."),
    ):
        st.info("Enable loading to inspect the selected ingestion period.")
        return

    metadata = load_ingestion_metadata()

    partitions = build_partition_status(
        metadata,
        start_date,
        end_date,
    )

    summary = calculate_pipeline_summary(partitions)

    monthly = calculate_monthly_partition_status(partitions)

    render_pipeline_summary(summary)

    st.divider()

    render_partition_heatmap(monthly)

    st.divider()

    render_partition_distribution(partitions)

    st.divider()

    render_partition_details(partitions)
