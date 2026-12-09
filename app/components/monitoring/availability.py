"""Visualize GBIF source availability."""

import altair as alt
import pandas as pd
import streamlit as st
from components.monitoring.backfill import render_backfill
from components.monitoring.snapshot_comparison import (
    render_snapshot_comparison,
)
from services.monitoring.availability import (
    enrich_dataset_counts,
    load_availability_snapshot,
    load_available_snapshots,
    load_dataset_reference,
    summarize_datasets,
    summarize_source_availability,
)

SOURCE_COLORS = {
    "eBird": "#386849",
    "Other datasets": "#91aabd",
}


def render_source_overview(
    counts: pd.DataFrame,
    periods: pd.DataFrame,
) -> None:
    """Render source availability indicators."""

    total = int(periods["total_observation_count"].sum())

    dataset_count = counts["dataset_key"].nunique()

    ebird_count = counts.loc[
        counts["source_group"] == "eBird",
        "observation_count",
    ].sum()

    ebird_share = ebird_count / total if total > 0 else None

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Available observations",
        f"{total:,}",
        help="Observation records available in GBIF.",
    )

    col2.metric(
        "Source datasets",
        f"{dataset_count:,}",
        help="Distinct datasets in the selected periods.",
    )

    col3.metric(
        "Monitored periods",
        f"{len(periods):,}",
    )

    col4.metric(
        "eBird share",
        f"{ebird_share:.1%}" if ebird_share is not None else "—",
        help=("Share of available records from datasets identified as eBird."),
    )

    first_period = periods["period_start"].min()
    last_period = periods["period_end"].max()

    st.caption(
        f"Observation period: {first_period:%d %b %Y} "
        f"– {last_period:%d %b %Y}. "
        "Counts represent source availability, "
        "not ingested or validated observations."
    )


def render_dataset_composition(
    counts: pd.DataFrame,
) -> None:
    """Visualize the contribution of individual datasets."""

    st.subheader("Dataset composition")

    summary = summarize_datasets(counts)

    if summary.empty:
        st.info("No dataset records available.")
        return

    metric = st.radio(
        "Display metric",
        options=[
            "observation_count",
            "observation_share",
        ],
        format_func=lambda value: {
            "observation_count": "Observation count",
            "observation_share": "Relative share",
        }[value],
        horizontal=True,
        key="availability_dataset_metric",
    )

    max_datasets = min(20, len(summary))

    if max_datasets > 1:
        top_n = st.slider(
            "Number of datasets",
            min_value=1,
            max_value=max_datasets,
            value=min(10, max_datasets),
            key="availability_top_datasets",
        )
    else:
        top_n = 1

    chart_data = summary.head(top_n)

    is_percentage = metric == "observation_share"

    chart = (
        alt.Chart(chart_data)
        .mark_bar(
            color="#528263",
            cornerRadiusEnd=3,
        )
        .encode(
            x=alt.X(
                f"{metric}:Q",
                title=(
                    "Share of observations"
                    if is_percentage
                    else "Available observations"
                ),
                axis=alt.Axis(format=".0%" if is_percentage else ",d"),
            ),
            y=alt.Y(
                "dataset_label:N",
                sort="-x",
                title=None,
                axis=alt.Axis(labelLimit=300),
            ),
            tooltip=[
                alt.Tooltip(
                    "dataset_title:N",
                    title="Dataset",
                ),
                alt.Tooltip(
                    "dataset_key:N",
                    title="Dataset key",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",d",
                ),
                alt.Tooltip(
                    "observation_share:Q",
                    title="Share",
                    format=".2%",
                ),
            ],
        )
        .properties(height=max(180, top_n * 32))
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    with st.expander("Detailed dataset statistics"):
        st.dataframe(
            summary[
                [
                    "dataset_title",
                    "dataset_key",
                    "observation_count",
                    "observation_share",
                ]
            ],
            column_config={
                "dataset_title": "Dataset",
                "dataset_key": "Dataset key",
                "observation_count": st.column_config.NumberColumn(
                    "Observations",
                    format="%d",
                ),
                "observation_share": st.column_config.ProgressColumn(
                    "Relative share",
                    min_value=0,
                    max_value=1,
                    format="percent",
                ),
            },
            hide_index=True,
            use_container_width=True,
        )


def render_historical_availability(
    counts: pd.DataFrame,
    granularity: str,
) -> None:
    """Visualize availability over observation periods."""

    st.subheader("Historical source availability")

    st.caption(
        "Observation counts by observation period "
        "as available at the selected snapshot date."
    )

    col1, col2 = st.columns(2)

    with col1:
        frequency = st.selectbox(
            "Time aggregation",
            options=(
                ["monthly", "yearly"]
                if granularity == "monthly"
                else ["daily", "monthly"]
            ),
            format_func=str.capitalize,
            key="availability_frequency",
        )

    with col2:
        metric = st.selectbox(
            "Display metric",
            options=[
                "observation_count",
                "observation_share",
            ],
            format_func=lambda value: {
                "observation_count": "Absolute counts",
                "observation_share": "Relative shares",
            }[value],
            key="availability_historical_metric",
        )

    summary = summarize_source_availability(
        counts,
        frequency,
    )

    if summary.empty:
        st.info("No source records available.")
        return

    is_percentage = metric == "observation_share"

    date_format = {
        "yearly": "%Y",
        "monthly": "%b %Y",
        "daily": "%d %b",
    }[frequency]

    summary["period_label"] = summary["period"].dt.strftime(date_format)

    period_order = (
        summary.sort_values("period")["period_label"].drop_duplicates().tolist()
    )

    chart = (
        alt.Chart(summary)
        .mark_bar()
        .encode(
            x=alt.X(
                "period_label:O",
                title="Observation period",
                sort=period_order,
                axis=alt.Axis(labelAngle=-45 if frequency != "yearly" else 0),
            ),
            y=alt.Y(
                f"{metric}:Q",
                title=("Relative share" if is_percentage else "Available observations"),
                stack="zero",
                scale=(
                    alt.Scale(domain=[0, 1]) if is_percentage else alt.Scale(zero=True)
                ),
                axis=alt.Axis(format=".0%" if is_percentage else ",d"),
            ),
            color=alt.Color(
                "source_group:N",
                title="Data source",
                scale=alt.Scale(
                    domain=list(SOURCE_COLORS),
                    range=list(SOURCE_COLORS.values()),
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    "period_label:N",
                    title="Observation period",
                ),
                alt.Tooltip(
                    "source_group:N",
                    title="Source",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Observations",
                    format=",d",
                ),
                alt.Tooltip(
                    "observation_share:Q",
                    title="Share",
                    format=".1%",
                ),
            ],
        )
        .properties(height=350)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "Counts reflect availability at the selected "
        "snapshot date. Recent observation periods "
        "may be affected by delayed data publication. "
        "Annual totals may cover incomplete years."
    )


def render_monthly_availability(
    counts: pd.DataFrame,
    periods: pd.DataFrame,
) -> None:
    """Render monthly availability for selected sources."""

    st.subheader("Monthly availability")

    source = st.selectbox(
        "Data source",
        options=[
            "All datasets",
            "eBird",
            "Other datasets",
        ],
        key="availability_heatmap_source",
    )

    calendar = periods[["period_start", "total_observation_count"]].copy()

    if source == "All datasets":
        calendar["observation_count"] = calendar["total_observation_count"]

    else:
        source_counts = (
            counts.loc[counts["source_group"] == source]
            .groupby("period_start", as_index=False)
            .agg(
                observation_count=(
                    "observation_count",
                    "sum",
                )
            )
        )

        calendar = calendar.merge(
            source_counts,
            on="period_start",
            how="left",
            validate="one_to_one",
        )

        calendar["observation_count"] = calendar["observation_count"].fillna(0)

    calendar["year"] = calendar["period_start"].dt.year

    calendar["month"] = calendar["period_start"].dt.month

    calendar["month_label"] = calendar["period_start"].dt.strftime("%b")

    month_order = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]

    chart = (
        alt.Chart(calendar)
        .mark_rect(
            cornerRadius=3,
            stroke="white",
        )
        .encode(
            x=alt.X(
                "month_label:O",
                title=None,
                sort=month_order,
                scale=alt.Scale(domain=month_order),
            ),
            y=alt.Y(
                "year:O",
                title="Observation year",
                sort="ascending",
            ),
            color=alt.Color(
                "observation_count:Q",
                title="Observations",
                scale=alt.Scale(
                    scheme="greens",
                    zero=True,
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    "period_start:T",
                    title="Observation month",
                    format="%B %Y",
                ),
                alt.Tooltip(
                    "observation_count:Q",
                    title="Available observations",
                    format=",d",
                ),
            ],
        )
        .properties(height=250)
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    st.caption(
        "Zero indicates no available records for "
        "the selected source in a monitored month. "
        "Blank cells represent unmonitored periods."
    )


def render_availability() -> None:
    """Render the GBIF source availability dashboard."""

    st.subheader("GBIF source availability")

    st.caption(
        "Monitor observation availability, "
        "source composition and delayed data publication."
    )

    col1, col2 = st.columns(2)

    with col1:
        granularity = st.selectbox(
            "Monitoring granularity",
            options=["monthly", "daily"],
            format_func=str.capitalize,
            key="availability_granularity",
        )

    snapshots = load_available_snapshots(granularity)

    if snapshots.empty:
        st.info(f"No successful {granularity} monitoring snapshots available.")
        return

    snapshot_labels = {
        row.snapshot_prefix: (f"{row.snapshot_date} · {row.config_hash[:8]}")
        for row in snapshots.itertuples(index=False)
    }

    with col2:
        selected_prefix = st.selectbox(
            "Monitoring snapshot",
            options=list(snapshot_labels),
            format_func=snapshot_labels.__getitem__,
            key="availability_snapshot",
        )

    counts, periods = load_availability_snapshot(selected_prefix)

    if periods.empty:
        st.info("No monitored observation periods.")
        return

    reference = load_dataset_reference()

    counts = enrich_dataset_counts(
        counts,
        reference,
    )

    if reference.empty or (counts["dataset_title"] == counts["dataset_key"]).any():
        st.warning(
            "Some dataset names are unavailable. "
            "Source group statistics may be incomplete."
        )

    # Reconcile dataset counts with period totals.
    reconciliation = periods[
        [
            "period_start",
            "period_end",
            "total_observation_count",
        ]
    ].merge(
        counts.groupby(
            ["period_start", "period_end"],
            as_index=False,
        )["observation_count"].sum(),
        on=["period_start", "period_end"],
        how="outer",
        validate="one_to_one",
    )

    reconciliation["observation_count"] = reconciliation["observation_count"].fillna(0)

    if (
        reconciliation["total_observation_count"].isna().any()
        or not reconciliation["total_observation_count"]
        .eq(reconciliation["observation_count"])
        .all()
    ):
        st.error("Dataset counts do not match period totals.")
        return

    # Filter by observation year.
    years = sorted(periods["period_start"].dt.year.unique().tolist())

    if granularity == "monthly":
        selected_years = st.multiselect(
            "Observation years",
            options=years,
            default=years,
            key="availability_years",
        )
    else:
        selected_years = years

    if not selected_years:
        st.info("Select at least one observation year.")
        return

    counts = counts.loc[counts["period_start"].dt.year.isin(selected_years)].copy()

    periods = periods.loc[periods["period_start"].dt.year.isin(selected_years)].copy()

    render_source_overview(
        counts,
        periods,
    )

    st.divider()

    render_dataset_composition(counts)

    st.divider()

    render_historical_availability(
        counts,
        granularity,
    )

    if granularity == "monthly":
        st.divider()

        render_monthly_availability(
            counts,
            periods,
        )

    st.divider()

    render_snapshot_comparison(
        snapshots=snapshots,
        selected_prefix=selected_prefix,
        current_counts=counts,
        current_periods=periods,
        reference=reference,
        granularity=granularity,
    )

    st.divider()

    render_backfill(
        periods=periods,
        granularity=granularity,
    )
