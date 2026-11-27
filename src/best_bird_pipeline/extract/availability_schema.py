"""Schema definitions for GBIF availability monitoring."""

from __future__ import annotations

from typing import Literal

import pandas as pd
import pyarrow as pa


Granularity = Literal["daily", "monthly"]


AVAILABILITY_COUNTS_SCHEMA = pa.schema([
    pa.field("snapshot_date", pa.date32(), nullable=False),
    pa.field(
        "extracted_at",
        pa.timestamp("us", tz="UTC"),
        nullable=False,
    ),
    pa.field("granularity", pa.string(), nullable=False),
    pa.field("period_start", pa.date32(), nullable=False),
    pa.field("period_end", pa.date32(), nullable=False),
    pa.field("dataset_key", pa.string(), nullable=False),
    pa.field("observation_count", pa.int64(), nullable=False),
    pa.field("config_hash", pa.string(), nullable=False),
])


AVAILABILITY_PERIODS_SCHEMA = pa.schema([
    pa.field("snapshot_date", pa.date32(), nullable=False),
    pa.field(
        "extracted_at",
        pa.timestamp("us", tz="UTC"),
        nullable=False,
    ),
    pa.field("granularity", pa.string(), nullable=False),
    pa.field("period_start", pa.date32(), nullable=False),
    pa.field("period_end", pa.date32(), nullable=False),
    pa.field(
        "total_observation_count",
        pa.int64(),
        nullable=False,
    ),
    pa.field("dataset_count", pa.int64(), nullable=False),
    pa.field("config_hash", pa.string(), nullable=False),
])


class AvailabilitySchemaError(ValueError):
    """Raised when availability data violates its schema."""


PERIOD_KEY = [
    "snapshot_date",
    "granularity",
    "period_start",
    "period_end",
    "config_hash",
]

COUNTS_KEY = [
    *PERIOD_KEY,
    "dataset_key",
]


def create_empty_dataframe(
    schema: pa.Schema,
) -> pd.DataFrame:
    """Create an empty DataFrame with the given schema."""

    return pa.Table.from_pylist(
        [],
        schema=schema,
    ).to_pandas(
        types_mapper=pd.ArrowDtype,
    )


def validate_schema(
    dataframe: pd.DataFrame,
    schema: pa.Schema,
    unique_key: list[str],
) -> pa.Table:
    """Validate availability data against an Arrow schema."""

    if not dataframe.columns.is_unique:
        raise AvailabilitySchemaError(
            "Duplicate column names."
        )

    if dataframe.columns.tolist() != schema.names:
        raise AvailabilitySchemaError(
            "DataFrame columns do not match schema."
        )

    for field in schema:
        if (
            not field.nullable
            and dataframe[field.name].isna().any()
        ):
            raise AvailabilitySchemaError(
                f"Missing values in {field.name}."
            )

    if dataframe.duplicated(subset=unique_key).any():
        raise AvailabilitySchemaError(
            "Duplicate aggregation keys."
        )

    try:
        table = pa.Table.from_pandas(
            dataframe,
            schema=schema,
            preserve_index=False,
            safe=True,
        )

        table.validate(full=True)

    except (pa.ArrowException, ValueError, TypeError) as exc:
        raise AvailabilitySchemaError(
            "Failed to validate Arrow schema."
        ) from exc

    return table


def validate_period_fields(
    dataframe: pd.DataFrame,
) -> None:
    """Validate common monitoring fields."""

    if not dataframe["granularity"].isin(
        ["daily", "monthly"]
    ).all():
        raise AvailabilitySchemaError(
            "Invalid granularity."
        )

    if (
        dataframe["period_start"]
        > dataframe["period_end"]
    ).any():
        raise AvailabilitySchemaError(
            "Invalid observation period."
        )

    if (
        dataframe["period_end"]
        >= dataframe["snapshot_date"]
    ).any():
        raise AvailabilitySchemaError(
            "Observation period must precede snapshot date."
        )

    daily = dataframe["granularity"].eq("daily")

    if (
        daily
        & dataframe["period_start"].ne(
            dataframe["period_end"]
        )
    ).any():
        raise AvailabilitySchemaError(
            "Daily periods must cover exactly one day."
        )


def normalize_counts(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """Validate and normalize dataset counts."""

    table = validate_schema(
        dataframe=dataframe,
        schema=AVAILABILITY_COUNTS_SCHEMA,
        unique_key=COUNTS_KEY,
    )

    result = table.to_pandas(
        types_mapper=pd.ArrowDtype,
    )

    validate_period_fields(result)

    if result["observation_count"].lt(0).any():
        raise AvailabilitySchemaError(
            "Observation counts must not be negative."
        )

    if result["dataset_key"].str.strip().eq("").any():
        raise AvailabilitySchemaError(
            "Dataset keys must not be empty."
        )

    return result


def normalize_periods(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """Validate and normalize period summaries."""

    table = validate_schema(
        dataframe=dataframe,
        schema=AVAILABILITY_PERIODS_SCHEMA,
        unique_key=PERIOD_KEY,
    )

    result = table.to_pandas(
        types_mapper=pd.ArrowDtype,
    )

    validate_period_fields(result)

    if result["total_observation_count"].lt(0).any():
        raise AvailabilitySchemaError(
            "Total observation counts must not be negative."
        )

    if result["dataset_count"].lt(0).any():
        raise AvailabilitySchemaError(
            "Dataset counts must not be negative."
        )

    invalid_zero_counts = (
        result["total_observation_count"].eq(0)
        != result["dataset_count"].eq(0)
    )

    if invalid_zero_counts.any():
        raise AvailabilitySchemaError(
            "Inconsistent observation and dataset counts."
        )

    return result