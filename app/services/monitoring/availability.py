"""Load and prepare GBIF availability monitoring data."""

import json
from io import BytesIO

import boto3
import pandas as pd
import streamlit as st

from best_bird_pipeline.config import get_settings

AVAILABILITY_PREFIX = "monitoring/gbif/availability"


def get_s3_client():
    """Create an S3 client using the configured region."""

    return boto3.client(
        "s3",
        region_name=get_settings().aws_region,
    )


@st.cache_data(ttl=300)
def load_available_snapshots(
    granularity: str,
) -> pd.DataFrame:
    """Discover successfully completed monitoring snapshots."""

    if granularity not in {"daily", "monthly"}:
        raise ValueError(f"Unsupported granularity: {granularity}")

    settings = get_settings()
    client = get_s3_client()

    paginator = client.get_paginator("list_objects_v2")

    snapshots = []

    for page in paginator.paginate(
        Bucket=settings.s3_bucket_name,
        Prefix=f"{AVAILABILITY_PREFIX}/{granularity}/",
    ):
        for obj in page.get("Contents", []):
            key = obj["Key"]

            if not key.endswith("/metadata.json"):
                continue

            response = client.get_object(
                Bucket=settings.s3_bucket_name,
                Key=key,
            )

            with response["Body"] as body:
                metadata = json.loads(body.read())

            if metadata.get("status") != "success":
                continue

            snapshots.append(
                {
                    "snapshot_date": metadata["snapshot_date"],
                    "granularity": metadata["granularity"],
                    "config_hash": metadata["config_hash"],
                    "snapshot_prefix": key.rsplit("/", 1)[0],
                }
            )

    result = pd.DataFrame(
        snapshots,
        columns=[
            "snapshot_date",
            "granularity",
            "config_hash",
            "snapshot_prefix",
        ],
    )

    if result.empty:
        return result

    result["snapshot_date"] = pd.to_datetime(result["snapshot_date"]).dt.date

    return result.sort_values(
        ["snapshot_date", "config_hash"],
        ascending=[False, True],
    ).reset_index(drop=True)


@st.cache_data(ttl=300)
def load_availability_snapshot(
    snapshot_prefix: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load dataset counts and period totals."""

    settings = get_settings()
    client = get_s3_client()

    frames = {}

    for name in ("counts", "periods"):
        response = client.get_object(
            Bucket=settings.s3_bucket_name,
            Key=f"{snapshot_prefix}/{name}.parquet",
        )

        with response["Body"] as body:
            frames[name] = pd.read_parquet(BytesIO(body.read()))

    for frame in frames.values():
        for column in (
            "snapshot_date",
            "period_start",
            "period_end",
        ):
            frame[column] = pd.to_datetime(frame[column])

    return frames["counts"], frames["periods"]


@st.cache_data(ttl=3600)
def load_dataset_reference() -> pd.DataFrame:
    """Load locally stored GBIF dataset metadata."""

    path = get_settings().dataset_reference_path

    if not path.exists():
        return pd.DataFrame(columns=["dataset_key", "dataset_title"])

    return pd.read_parquet(path)


def enrich_dataset_counts(
    counts: pd.DataFrame,
    reference: pd.DataFrame,
) -> pd.DataFrame:
    """Add human-readable dataset names."""

    result = counts.merge(
        reference[["dataset_key", "dataset_title"]],
        on="dataset_key",
        how="left",
        validate="many_to_one",
    )

    result["dataset_title"] = (
        result["dataset_title"].astype("string").fillna(result["dataset_key"])
    )

    result["dataset_label"] = (
        result["dataset_title"]
        + " ("
        + result["dataset_key"].astype("string").str[:8]
        + ")"
    )

    result["source_group"] = "Other datasets"

    ebird_mask = result["dataset_title"].str.contains(
        "ebird",
        case=False,
        na=False,
    )

    result.loc[ebird_mask, "source_group"] = "eBird"

    return result


def summarize_datasets(
    counts: pd.DataFrame,
) -> pd.DataFrame:
    """Calculate dataset counts and relative shares."""

    result = (
        counts.groupby(
            ["dataset_key", "dataset_title", "dataset_label"],
            as_index=False,
        )
        .agg(observation_count=("observation_count", "sum"))
        .sort_values(
            "observation_count",
            ascending=False,
        )
        .reset_index(drop=True)
    )

    total = result["observation_count"].sum()

    result["observation_share"] = (
        result["observation_count"] / total if total > 0 else float("nan")
    )

    return result


def summarize_source_availability(
    counts: pd.DataFrame,
    frequency: str,
) -> pd.DataFrame:
    """Aggregate observation counts by source and period."""

    if frequency not in {"yearly", "monthly", "daily"}:
        raise ValueError(f"Unsupported frequency: {frequency}")

    result = counts.copy()

    if frequency == "yearly":
        result["period"] = result["period_start"].dt.to_period("Y").dt.to_timestamp()

    elif frequency == "monthly":
        result["period"] = result["period_start"].dt.to_period("M").dt.to_timestamp()

    else:
        result["period"] = result["period_start"]

    result = result.groupby(
        ["period", "source_group"],
        as_index=False,
    ).agg(observation_count=("observation_count", "sum"))

    period_totals = result.groupby("period")["observation_count"].transform("sum")

    result["observation_share"] = result["observation_count"] / period_totals.where(
        period_totals > 0
    )

    return result


def get_comparable_snapshots(
    snapshots: pd.DataFrame,
    selected_prefix: str,
) -> pd.DataFrame:
    """Find older snapshots with the same configuration."""

    selected = snapshots.loc[snapshots["snapshot_prefix"] == selected_prefix].iloc[0]

    comparable = snapshots.loc[
        (snapshots["config_hash"] == selected["config_hash"])
        & (snapshots["granularity"] == selected["granularity"])
        & (snapshots["snapshot_date"] < selected["snapshot_date"])
    ]

    return comparable.sort_values(
        "snapshot_date",
        ascending=False,
    ).reset_index(drop=True)


def compare_period_availability(
    previous_periods: pd.DataFrame,
    current_periods: pd.DataFrame,
) -> pd.DataFrame:
    """Compare availability for overlapping observation periods."""

    columns = [
        "period_start",
        "period_end",
        "total_observation_count",
    ]

    previous = previous_periods[columns].rename(
        columns={"total_observation_count": "previous_count"}
    )

    current = current_periods[columns].rename(
        columns={"total_observation_count": "current_count"}
    )

    comparison = previous.merge(
        current,
        on=["period_start", "period_end"],
        how="inner",
        validate="one_to_one",
    )

    comparison["net_change"] = (
        comparison["current_count"] - comparison["previous_count"]
    )

    comparison["relative_change"] = comparison["net_change"] / comparison[
        "previous_count"
    ].where(comparison["previous_count"] > 0)

    return comparison.sort_values("period_start").reset_index(drop=True)


def compare_dataset_availability(
    previous_counts: pd.DataFrame,
    current_counts: pd.DataFrame,
    period_comparison: pd.DataFrame,
) -> pd.DataFrame:
    """Compare dataset counts across shared periods."""

    period_keys = ["period_start", "period_end"]

    shared_periods = period_comparison[period_keys].drop_duplicates()

    previous = (
        previous_counts.merge(
            shared_periods,
            on=period_keys,
            how="inner",
            validate="many_to_one",
        )
        .groupby("dataset_key", as_index=False)
        .agg(previous_count=("observation_count", "sum"))
    )

    current = (
        current_counts.merge(
            shared_periods,
            on=period_keys,
            how="inner",
            validate="many_to_one",
        )
        .groupby("dataset_key", as_index=False)
        .agg(current_count=("observation_count", "sum"))
    )

    comparison = previous.merge(
        current,
        on="dataset_key",
        how="outer",
        validate="one_to_one",
    )

    count_columns = [
        "previous_count",
        "current_count",
    ]

    comparison[count_columns] = comparison[count_columns].fillna(0).astype("int64")

    comparison["net_change"] = (
        comparison["current_count"] - comparison["previous_count"]
    )

    comparison["relative_change"] = comparison["net_change"] / comparison[
        "previous_count"
    ].where(comparison["previous_count"] > 0)

    return comparison.sort_values(
        "net_change",
        ascending=False,
    ).reset_index(drop=True)
