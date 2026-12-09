"""Visualize changes between GBIF availability snapshots."""

import altair as alt
import pandas as pd
import streamlit as st
from services.monitoring.availability import (
    compare_dataset_availability,
    compare_period_availability,
    get_comparable_snapshots,
    load_availability_snapshot,
)

POSITIVE_COLOR = "#528263"
NEGATIVE_COLOR = "#C87568"
NEUTRAL_COLOR = "#B8BDB8"


def render_comparison_kpis(
    comparison: pd.DataFrame,
) -> None:
    """Render summary indicators for shared periods."""

    previous_total = int(comparison["previous_count"].sum())

    current_total = int(comparison["current_count"].sum())

    net_change = current_total - previous_total

    relative_change = net_change / previous_total if previous_total > 0 else None

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Previous availability",
        f"{previous_total:,}",
    )

    col2.metric(
        "Current availability",
        f"{current_total:,}",
    )

    col3.metric(
        "Net change",
        f"{net_change:+,}",
    )

    col4.metric(
        "Relative change",
        f"{relative_change:+.2%}" if relative_change is not None else "—",
    )

    increased = int((comparison["net_change"] > 0).sum())

    decreased = int((comparison["net_change"] < 0).sum())

    unchanged = int((comparison["net_change"] == 0).sum())

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Compared periods", len(comparison))
    col2.metric("Increased", increased)
    col3.metric("Decreased", decreased)
    col4.metric("Unchanged", unchanged)

    st.caption("Only observation periods included in both snapshots are compared.")


def render_period_changes(
    comparison: pd.DataFrame,
    granularity: str,
) -> None:
    """Visualize availability changes by observation period."""

    st.markdown("#### Changes by observation period")

    data = comparison.copy()

    date_format = "%b %Y" if granularity == "monthly" else "%d %b %Y"

    data["period_label"] = data["period_start"].dt.strftime(date_format)

    chart = (
        alt.Chart(data)
        .mark_bar(cornerRadiusEnd=2)
        .encode(
            x=alt.X(
                "period_label:O",
                title="Observation period",
                sort=data["period_label"].tolist(),
                axis=alt.Axis(labelAngle=-45),
            ),
            y=alt.Y(
                "net_change:Q",
                title="Net change in available records",
            ),
            color=alt.condition(
                alt.datum.net_change >= 0,
                alt.value(POSITIVE_COLOR),
                alt.value(NEGATIVE_COLOR),
            ),
            tooltip=[
                alt.Tooltip(
                    "period_label:N",
                    title="Observation period",
                ),
                alt.Tooltip(
                    "previous_count:Q",
                    title="Previous count",
                    format=",d",
                ),
                alt.Tooltip(
                    "current_count:Q",
                    title="Current count",
                    format=",d",
                ),
                alt.Tooltip(
                    "net_change:Q",
                    title="Net change",
                    format="+,d",
                ),
                alt.Tooltip(
                    "relative_change:Q",
                    title="Relative change",
                    format="+.2%",
                ),
            ],
        )
        .properties(height=300)
    )

    zero_line = (
        alt.Chart(pd.DataFrame({"zero": [0]}))
        .mark_rule(color=NEUTRAL_COLOR)
        .encode(y="zero:Q")
    )

    st.altair_chart(
        chart + zero_line,
        use_container_width=True,
    )

    with st.expander("Detailed period comparison"):
        st.dataframe(
            data[
                [
                    "period_start",
                    "period_end",
                    "previous_count",
                    "current_count",
                    "net_change",
                    "relative_change",
                ]
            ],
            column_config={
                "relative_change": (
                    st.column_config.NumberColumn(
                        "Relative change",
                        format="percent",
                    )
                ),
            },
            hide_index=True,
            use_container_width=True,
        )


def render_dataset_changes(
    comparison: pd.DataFrame,
    reference: pd.DataFrame,
) -> None:
    """Visualize dataset contributions to availability changes."""

    st.markdown("#### Changes by dataset")

    data = comparison.merge(
        reference[["dataset_key", "dataset_title"]],
        on="dataset_key",
        how="left",
        validate="many_to_one",
    )

    data["dataset_title"] = (
        data["dataset_title"].astype("string").fillna(data["dataset_key"])
    )

    data["dataset_label"] = (
        data["dataset_title"]
        + " ("
        + data["dataset_key"].astype("string").str[:8]
        + ")"
    )

    changed = data.loc[data["net_change"] != 0].copy()

    if changed.empty:
        st.info("No dataset count changes detected.")
        return

    changed["absolute_change"] = changed["net_change"].abs()

    chart_data = changed.sort_values(
        "absolute_change",
        ascending=False,
    ).head(15)

    chart = (
        alt.Chart(chart_data)
        .mark_bar(cornerRadiusEnd=2)
        .encode(
            x=alt.X(
                "net_change:Q",
                title="Net change in available records",
            ),
            y=alt.Y(
                "dataset_label:N",
                title=None,
                sort="-x",
                axis=alt.Axis(labelLimit=300),
            ),
            color=alt.condition(
                alt.datum.net_change >= 0,
                alt.value(POSITIVE_COLOR),
                alt.value(NEGATIVE_COLOR),
            ),
            tooltip=[
                alt.Tooltip(
                    "dataset_title:N",
                    title="Dataset",
                ),
                alt.Tooltip(
                    "previous_count:Q",
                    title="Previous count",
                    format=",d",
                ),
                alt.Tooltip(
                    "current_count:Q",
                    title="Current count",
                    format=",d",
                ),
                alt.Tooltip(
                    "net_change:Q",
                    title="Net change",
                    format="+,d",
                ),
                alt.Tooltip(
                    "relative_change:Q",
                    title="Relative change",
                    format="+.2%",
                ),
            ],
        )
        .properties(height=max(180, len(chart_data) * 32))
    )

    st.altair_chart(
        chart,
        use_container_width=True,
    )

    with st.expander("Detailed dataset comparison"):
        st.dataframe(
            data[
                [
                    "dataset_title",
                    "dataset_key",
                    "previous_count",
                    "current_count",
                    "net_change",
                    "relative_change",
                ]
            ],
            column_config={
                "relative_change": (
                    st.column_config.NumberColumn(
                        "Relative change",
                        format="percent",
                    )
                ),
            },
            hide_index=True,
            use_container_width=True,
        )


def render_snapshot_comparison(
    snapshots: pd.DataFrame,
    selected_prefix: str,
    current_counts: pd.DataFrame,
    current_periods: pd.DataFrame,
    reference: pd.DataFrame,
    granularity: str,
) -> None:
    """Render comparisons between compatible snapshots."""

    st.subheader("Snapshot comparison")

    st.caption(
        "Compare source availability across snapshots with identical configurations."
    )

    comparable = get_comparable_snapshots(
        snapshots,
        selected_prefix,
    )

    if comparable.empty:
        st.info("No older snapshot with the same configuration is available yet.")
        return

    labels = {
        row.snapshot_prefix: (f"{row.snapshot_date} · {row.config_hash[:8]}")
        for row in comparable.itertuples(index=False)
    }

    previous_prefix = st.selectbox(
        "Compare with previous snapshot",
        options=list(labels),
        format_func=labels.__getitem__,
        key="availability_comparison_snapshot",
    )

    previous_counts, previous_periods = load_availability_snapshot(previous_prefix)

    period_comparison = compare_period_availability(
        previous_periods,
        current_periods,
    )

    if period_comparison.empty:
        st.info("The selected snapshots have no overlapping observation periods.")
        return

    dataset_comparison = compare_dataset_availability(
        previous_counts,
        current_counts,
        period_comparison,
    )

    # Reconcile dataset counts with period totals.
    if (
        dataset_comparison["previous_count"].sum()
        != period_comparison["previous_count"].sum()
        or dataset_comparison["current_count"].sum()
        != period_comparison["current_count"].sum()
    ):
        st.error("Dataset counts do not match period totals.")
        return

    first_period = period_comparison["period_start"].min()

    last_period = period_comparison["period_end"].max()

    st.caption(
        f"Shared observation period: {first_period:%d %b %Y} – {last_period:%d %b %Y}"
    )

    render_comparison_kpis(period_comparison)

    st.divider()

    render_period_changes(
        period_comparison,
        granularity,
    )

    st.divider()

    render_dataset_changes(
        dataset_comparison,
        reference,
    )

    st.caption(
        "Changes represent net differences in GBIF "
        "availability. Records may have been added, "
        "removed or corrected between snapshots."
    )
