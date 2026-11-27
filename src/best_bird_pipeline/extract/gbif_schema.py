"""Normalize GBIF occurrence data into a common schema."""

from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime
from typing import Any, Literal

import pandas as pd
import pyarrow as pa

logger = logging.getLogger(__name__)


ExtractionSource = Literal[
    "gbif_search",
    "gbif_batch",
]


GBIF_SCHEMA = pa.schema(
    [
        # Identification and provenance
        pa.field("gbifID", pa.string(), nullable=False),
        pa.field("occurrenceID", pa.string()),
        pa.field("datasetKey", pa.string()),
        pa.field("collectionCode", pa.string()),
        pa.field("institutionCode", pa.string()),
        pa.field("catalogNumber", pa.string()),
        pa.field("license", pa.string()),
        pa.field("rightsHolder", pa.string()),
        # Taxonomy
        pa.field("speciesKey", pa.int64(), nullable=False),
        pa.field("taxonKey", pa.int64()),
        pa.field("scientificName", pa.string()),
        pa.field("species", pa.string()),
        pa.field("taxonRank", pa.string()),
        pa.field("genus", pa.string()),
        pa.field("family", pa.string()),
        pa.field("order", pa.string()),
        pa.field("class", pa.string()),
        # Temporal information
        pa.field("eventDate", pa.string()),
        pa.field("observation_date", pa.date32(), nullable=False),
        pa.field("year", pa.int64(), nullable=False),
        pa.field("month", pa.int64(), nullable=False),
        pa.field("day", pa.int64(), nullable=False),
        pa.field("lastInterpreted", pa.timestamp("us", tz="UTC")),
        # Spatial information
        pa.field("decimalLatitude", pa.float64()),
        pa.field("decimalLongitude", pa.float64()),
        pa.field("coordinateUncertaintyInMeters", pa.float64()),
        pa.field("countryCode", pa.string()),
        pa.field("stateProvince", pa.string()),
        pa.field("locality", pa.string()),
        pa.field("elevation", pa.float64()),
        # Observation information
        pa.field("individualCount", pa.int64()),
        pa.field("recordedBy", pa.string()),
        pa.field("identifiedBy", pa.string()),
        pa.field("basisOfRecord", pa.string()),
        pa.field("occurrenceStatus", pa.string()),
        pa.field("establishmentMeans", pa.string()),
        pa.field("issues", pa.list_(pa.string())),
        # Technical metadata
        pa.field("extraction_source", pa.string(), nullable=False),
        pa.field(
            "extracted_at",
            pa.timestamp("us", tz="UTC"),
            nullable=False,
        ),
        pa.field("download_key", pa.string()),
    ]
)


REQUIRED_INPUT_COLUMNS = frozenset(
    {
        "gbifID",
        "speciesKey",
        "year",
        "month",
        "day",
    }
)


class GBIFSchemaError(ValueError):
    """Raised when occurrence data violates the schema."""


def normalize_recorded_by(value: Any) -> str | None:
    """Normalize observer identifiers."""

    if pd.isna(value):
        return None

    observers = re.split(r"[;|]", str(value))

    observers = sorted({observer.strip() for observer in observers if observer.strip()})

    return ";".join(observers) if observers else None


def normalize_issues(value: Any) -> list[str]:
    """Normalize GBIF issue representations."""

    if isinstance(value, list):
        issues = value

    elif pd.isna(value):
        return []

    else:
        issues = str(value).split(";")

    return sorted({issue.strip() for issue in issues if issue.strip()})


def derive_observation_date(
    dataframe: pd.DataFrame,
) -> pd.Series:
    """Derive a valid daily observation date."""

    date_parts = (
        dataframe[["year", "month", "day"]]
        .apply(pd.to_numeric, errors="coerce")
        .astype("float64")
    )

    date_parts = date_parts.where(date_parts.mod(1).eq(0))

    return pd.to_datetime(
        date_parts,
        errors="coerce",
    ).dt.normalize()


def create_empty_dataframe() -> pd.DataFrame:
    """Create an empty DataFrame with the GBIF schema."""

    table = pa.Table.from_pylist(
        [],
        schema=GBIF_SCHEMA,
    )

    return table.to_pandas(types_mapper=pd.ArrowDtype)


def cast_columns(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """Cast columns according to the GBIF schema."""

    dataframe = dataframe.copy()

    for field in GBIF_SCHEMA:
        column = field.name
        dtype = field.type

        if column not in dataframe.columns:
            dataframe[column] = pd.NA

        if pa.types.is_string(dtype):
            dataframe[column] = dataframe[column].astype("string")

        elif pa.types.is_integer(dtype):
            dataframe[column] = pd.to_numeric(
                dataframe[column],
                errors="raise",
            ).astype("Int64")

        elif pa.types.is_floating(dtype):
            dataframe[column] = pd.to_numeric(
                dataframe[column],
                errors="raise",
            ).astype("Float64")

        elif pa.types.is_timestamp(dtype):
            dataframe[column] = pd.to_datetime(
                dataframe[column],
                errors="raise",
                utc=True,
                format="mixed",
            )

        elif pa.types.is_date32(dtype):
            dataframe[column] = pd.to_datetime(
                dataframe[column],
                errors="raise",
            ).dt.date

    return dataframe[GBIF_SCHEMA.names]


def validate_schema(
    dataframe: pd.DataFrame,
) -> pa.Table:
    """Validate occurrence data against the Arrow schema."""

    if not dataframe.columns.is_unique:
        raise GBIFSchemaError("Duplicate column names detected.")

    if list(dataframe.columns) != GBIF_SCHEMA.names:
        raise GBIFSchemaError("Unexpected columns or column order.")

    for field in GBIF_SCHEMA:
        if not field.nullable and dataframe[field.name].isna().any():
            raise GBIFSchemaError(f"Missing values in {field.name}.")

    if dataframe["gbifID"].duplicated().any():
        raise GBIFSchemaError("Duplicate GBIF IDs detected.")

    if dataframe["gbifID"].str.strip().eq("").any():
        raise GBIFSchemaError("Empty GBIF IDs detected.")

    try:
        table = pa.Table.from_pandas(
            dataframe,
            schema=GBIF_SCHEMA,
            preserve_index=False,
            safe=True,
        )

        table.validate(full=True)

    except (pa.ArrowException, ValueError, TypeError) as exc:
        raise GBIFSchemaError("Data does not match the GBIF Arrow schema.") from exc

    return table


def normalize_occurrences(
    dataframe: pd.DataFrame,
    source: ExtractionSource,
    start_date: date,
    end_date: date,
    download_key: str | None = None,
) -> pd.DataFrame:
    """Normalize occurrence data from either GBIF API."""

    if source not in {"gbif_search", "gbif_batch"}:
        raise GBIFSchemaError(f"Unknown extraction source: {source}")

    if start_date > end_date:
        raise GBIFSchemaError("Invalid extraction date range.")

    if source == "gbif_batch" and not download_key:
        raise GBIFSchemaError("A batch download key is required.")

    if dataframe.empty:
        return create_empty_dataframe()

    dataframe = dataframe.copy()

    if not dataframe.columns.is_unique:
        raise GBIFSchemaError("Duplicate input column names.")

    missing_columns = REQUIRED_INPUT_COLUMNS - set(dataframe.columns)

    if missing_columns:
        raise GBIFSchemaError(f"Missing required columns: {missing_columns}")

    # Normalize observer information
    if "recordedBy" in dataframe.columns:
        dataframe["recordedBy"] = dataframe["recordedBy"].map(normalize_recorded_by)

    # Normalize issue representation
    if "issues" in dataframe.columns:
        dataframe["issues"] = dataframe["issues"].map(normalize_issues)

    # Derive observation date
    dataframe["observation_date"] = derive_observation_date(dataframe)

    # Validate observation dates
    invalid_dates = dataframe["observation_date"].isna()

    if invalid_dates.any():
        raise GBIFSchemaError(f"{invalid_dates.sum()} invalid observation dates.")

    # Validate requested date range
    outside_range = ~dataframe["observation_date"].between(
        pd.Timestamp(start_date),
        pd.Timestamp(end_date),
    )

    if outside_range.any():
        raise GBIFSchemaError(
            f"{outside_range.sum()} observations outside the requested date range."
        )

    # Add technical metadata
    dataframe["extraction_source"] = source
    dataframe["extracted_at"] = datetime.now(UTC)
    dataframe["download_key"] = download_key

    # Convert columns
    try:
        dataframe = cast_columns(dataframe)
    except (ValueError, TypeError, OverflowError) as exc:
        raise GBIFSchemaError("Failed to cast columns to the GBIF schema.") from exc

    # Validate schema
    table = validate_schema(dataframe)

    logger.info(
        "Normalized %s observations from %s",
        len(dataframe),
        source,
    )

    return table.to_pandas(types_mapper=pd.ArrowDtype)


def normalize_search(
    dataframe: pd.DataFrame,
    observation_date: date,
) -> pd.DataFrame:
    """Normalize GBIF Search API observations."""

    dataframe = dataframe.copy()

    if not dataframe.columns.is_unique:
        raise GBIFSchemaError("Duplicate Search API columns.")

    if "gbifID" not in dataframe.columns and "key" in dataframe.columns:
        dataframe = dataframe.rename(columns={"key": "gbifID"})

    elif {"gbifID", "key"}.issubset(dataframe.columns):
        matches = (
            dataframe["gbifID"]
            .astype("string")
            .eq(dataframe["key"].astype("string"))
            .fillna(False)
        )

        if not matches.all():
            raise GBIFSchemaError("GBIF ID and key do not match.")

    return normalize_occurrences(
        dataframe=dataframe,
        source="gbif_search",
        start_date=observation_date,
        end_date=observation_date,
    )


def normalize_batch(
    dataframe: pd.DataFrame,
    start_date: date,
    end_date: date,
    download_key: str,
) -> pd.DataFrame:
    """Normalize GBIF Batch API observations."""

    dataframe = dataframe.copy()

    if not dataframe.columns.is_unique:
        raise GBIFSchemaError("Duplicate Batch API columns.")

    if "issue" in dataframe.columns:
        if "issues" in dataframe.columns:
            raise GBIFSchemaError("Both issue and issues columns exist.")

        dataframe = dataframe.rename(columns={"issue": "issues"})

    return normalize_occurrences(
        dataframe=dataframe,
        source="gbif_batch",
        start_date=start_date,
        end_date=end_date,
        download_key=download_key,
    )
