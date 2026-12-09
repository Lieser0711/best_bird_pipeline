"""Load and analyze GBIF ingestion metadata."""

import json

import pandas as pd
import streamlit as st
from services.monitoring.availability import get_s3_client

from best_bird_pipeline.config import get_settings


@st.cache_data(ttl=300)
def load_ingestion_metadata() -> pd.DataFrame:
    """Load daily GBIF ingestion metadata from S3."""

    settings = get_settings()
    client = get_s3_client()

    raw_prefix = settings.s3_raw_prefix.strip("/")
    metadata_prefix = f"{raw_prefix}/metadata/gbif/"
    data_prefix = f"{raw_prefix}/gbif/"

    paginator = client.get_paginator("list_objects_v2")

    # Discover existing raw data objects.
    data_keys = {
        obj["Key"]
        for page in paginator.paginate(
            Bucket=settings.s3_bucket_name,
            Prefix=data_prefix,
        )
        for obj in page.get("Contents", [])
        if obj["Key"].endswith(".parquet")
    }

    records = []

    for page in paginator.paginate(
        Bucket=settings.s3_bucket_name,
        Prefix=metadata_prefix,
    ):
        for obj in page.get("Contents", []):
            key = obj["Key"]

            if not key.endswith(".json"):
                continue

            response = client.get_object(
                Bucket=settings.s3_bucket_name,
                Key=key,
            )

            with response["Body"] as body:
                metadata = json.loads(body.read())

            metadata["metadata_key"] = key
            metadata["data_exists"] = metadata.get("data_key") in data_keys

            records.append(metadata)

    columns = [
        "status",
        "observation_date",
        "config_hash",
        "extraction_source",
        "download_key",
        "data_key",
        "schema_version",
        "observation_count",
        "completed_at",
        "metadata_key",
        "data_exists",
    ]

    result = pd.DataFrame(records).reindex(columns=columns)

    result["observation_date"] = pd.to_datetime(result["observation_date"])

    result["completed_at"] = pd.to_datetime(
        result["completed_at"],
        utc=True,
    )

    result["observation_count"] = pd.to_numeric(result["observation_count"]).astype(
        "Int64"
    )

    return result.sort_values("observation_date").reset_index(drop=True)


def get_successful_ingestions(
    metadata: pd.DataFrame,
) -> pd.DataFrame:
    """Return successful and available daily partitions."""

    successful = metadata.loc[
        metadata["status"].eq("success")
        & metadata["data_exists"].eq(True)
        & metadata["observation_date"].notna()
        & metadata["observation_count"].notna()
        & metadata["observation_count"].ge(0)
        & metadata["config_hash"].notna()
        & metadata["completed_at"].notna()
    ].copy()

    if successful["observation_date"].duplicated().any():
        raise ValueError("Duplicate successful daily ingestion metadata.")

    return successful


def compare_ingestion_availability(
    metadata: pd.DataFrame,
    periods: pd.DataFrame,
) -> pd.DataFrame:
    """Compare source availability with ingested raw records."""

    successful = get_successful_ingestions(metadata)

    records = []

    for period in periods.itertuples(index=False):
        start = pd.Timestamp(period.period_start)
        end = pd.Timestamp(period.period_end)

        expected_days = (end - start).days + 1

        selected = successful.loc[
            successful["observation_date"].between(
                start,
                end,
            )
        ]

        ingested_days = selected["observation_date"].nunique()

        ingested_count = (
            int(selected["observation_count"].sum()) if ingested_days > 0 else None
        )

        available_count = int(period.total_observation_count)

        config_count = selected["config_hash"].nunique()

        ingestion_coverage = ingested_days / expected_days

        count_difference = None
        relative_difference = None

        if ingested_days == 0:
            status = "Not ingested"

        elif ingested_days < expected_days:
            status = "Incomplete ingestion"

        elif config_count > 1:
            status = "Mixed configuration"

        else:
            count_difference = available_count - ingested_count

            if ingested_count > 0:
                relative_difference = count_difference / ingested_count

            if count_difference > 0:
                status = "Refresh candidate"

            elif count_difference < 0:
                status = "Source count decreased"

            else:
                status = "Count matched"

        records.append(
            {
                "period_start": start,
                "period_end": end,
                "available_count": available_count,
                "ingested_count": ingested_count,
                "expected_days": expected_days,
                "ingested_days": ingested_days,
                "missing_days": expected_days - ingested_days,
                "ingestion_coverage": ingestion_coverage,
                "config_count": config_count,
                "count_difference": count_difference,
                "relative_difference": relative_difference,
                "oldest_ingestion_at": selected["completed_at"].min(),
                "latest_ingestion_at": selected["completed_at"].max(),
                "status": status,
            }
        )

    return pd.DataFrame(records)
