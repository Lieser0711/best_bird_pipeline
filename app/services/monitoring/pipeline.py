"""Analyze GBIF pipeline status and ingestion completeness."""

from datetime import date

import pandas as pd
from services.monitoring.ingestion import (
    get_successful_ingestions,
)

PARTITION_STATUSES = [
    "Success",
    "Missing",
    "Missing data file",
    "In progress",
    "Failed",
    "Invalid metadata",
    "Unknown status",
]


def build_partition_status(
    metadata: pd.DataFrame,
    start_date: date,
    end_date: date,
) -> pd.DataFrame:
    """Evaluate ingestion status for every expected day."""

    if start_date > end_date:
        raise ValueError("Start date must not be after end date.")

    calendar = pd.DataFrame(
        {
            "observation_date": pd.date_range(
                start=start_date,
                end=end_date,
                freq="D",
            )
        }
    )

    metadata = metadata.copy()

    metadata["observation_date"] = pd.to_datetime(
        metadata["observation_date"]
    ).dt.normalize()

    metadata = metadata.loc[
        metadata["observation_date"].between(
            pd.Timestamp(start_date),
            pd.Timestamp(end_date),
        )
    ]

    successful = get_successful_ingestions(metadata)

    successful_dates = set(successful["observation_date"])

    result = calendar.merge(
        metadata,
        on="observation_date",
        how="left",
        validate="one_to_one",
        indicator=True,
    )

    result["partition_status"] = "Unknown status"

    result.loc[
        result["_merge"].eq("left_only"),
        "partition_status",
    ] = "Missing"

    result.loc[
        result["status"].eq("in_progress"),
        "partition_status",
    ] = "In progress"

    result.loc[
        result["status"].eq("failed"),
        "partition_status",
    ] = "Failed"

    result.loc[
        result["status"].eq("success"),
        "partition_status",
    ] = "Invalid metadata"

    result.loc[
        result["status"].eq("success")
        & result["data_key"].notna()
        & result["data_exists"].eq(False),
        "partition_status",
    ] = "Missing data file"

    result.loc[
        result["observation_date"].isin(successful_dates),
        "partition_status",
    ] = "Success"

    result["is_successful"] = result["partition_status"].eq("Success")

    result["year"] = result["observation_date"].dt.year
    result["month"] = result["observation_date"].dt.month

    result["month_start"] = (
        result["observation_date"].dt.to_period("M").dt.to_timestamp()
    )

    return result.drop(columns="_merge")


def calculate_pipeline_summary(
    partitions: pd.DataFrame,
) -> dict:
    """Calculate overall ingestion completeness metrics."""

    expected_days = len(partitions)

    successful_days = int(partitions["is_successful"].sum())

    status = partitions["partition_status"]

    successful = partitions.loc[partitions["is_successful"]]

    return {
        "expected_days": expected_days,
        "successful_days": successful_days,
        "missing_days": int(status.eq("Missing").sum()),
        "failed_days": int(status.eq("Failed").sum()),
        "in_progress_days": int(status.eq("In progress").sum()),
        "problematic_days": (expected_days - successful_days),
        "ingestion_completeness": (
            successful_days / expected_days if expected_days > 0 else None
        ),
        "total_raw_records": int(successful["observation_count"].sum()),
        "empty_partitions": int(successful["observation_count"].eq(0).sum()),
        "last_successful_ingestion": (successful["completed_at"].max()),
        "latest_ingested_date": (successful["observation_date"].max()),
    }


def calculate_monthly_partition_status(
    partitions: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate daily ingestion status by month."""

    monthly = partitions.groupby(
        ["month_start", "year", "month"],
        as_index=False,
    ).agg(
        expected_days=("observation_date", "count"),
        successful_days=("is_successful", "sum"),
    )

    monthly["problematic_days"] = monthly["expected_days"] - monthly["successful_days"]

    monthly["ingestion_completeness"] = (
        monthly["successful_days"] / monthly["expected_days"]
    )

    monthly["status"] = "Incomplete"

    monthly.loc[
        monthly["successful_days"].eq(0),
        "status",
    ] = "No successful ingestion"

    monthly.loc[
        monthly["successful_days"].eq(monthly["expected_days"]),
        "status",
    ] = "Complete"

    return monthly.sort_values("month_start").reset_index(drop=True)
