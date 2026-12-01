"""Normalize Open-Meteo data into a common schema."""

from __future__ import annotations

import logging
from datetime import date

import numpy as np
import pandas as pd
import pyarrow as pa

from best_bird_pipeline.extract.open_meteo_api import (
    WEATHER_VARIABLES,
)

logger = logging.getLogger(__name__)


WEATHER_SCHEMA = pa.schema(
    [
        pa.field("grid_id", pa.string(), nullable=False),
        pa.field(
            "weather_date",
            pa.date32(),
            nullable=False,
        ),
        pa.field(
            "requested_latitude",
            pa.float64(),
            nullable=False,
        ),
        pa.field(
            "requested_longitude",
            pa.float64(),
            nullable=False,
        ),
        pa.field("latitude", pa.float64(), nullable=False),
        pa.field("longitude", pa.float64(), nullable=False),
        pa.field("elevation", pa.float64()),
        pa.field("temperature_2m_mean", pa.float64()),
        pa.field("precipitation_sum", pa.float64()),
        pa.field("wind_speed_10m_max", pa.float64()),
        pa.field("weather_model", pa.string(), nullable=False),
        pa.field("timezone", pa.string(), nullable=False),
        pa.field(
            "extraction_source",
            pa.string(),
            nullable=False,
        ),
        pa.field(
            "extracted_at",
            pa.timestamp("us", tz="UTC"),
            nullable=False,
        ),
    ]
)


WEATHER_KEY = [
    "grid_id",
    "weather_date",
]


class WeatherSchemaError(ValueError):
    """Raised when weather data violates the schema."""


def create_empty_dataframe() -> pd.DataFrame:
    """Create an empty DataFrame with the weather schema."""

    return pa.Table.from_pylist(
        [],
        schema=WEATHER_SCHEMA,
    ).to_pandas(
        types_mapper=pd.ArrowDtype,
    )


def validate_input_columns(
    dataframe: pd.DataFrame,
) -> None:
    """Validate input column names."""

    if not dataframe.columns.is_unique:
        raise WeatherSchemaError("Duplicate column names.")

    expected_columns = set(WEATHER_SCHEMA.names)

    actual_columns = set(dataframe.columns)

    missing_columns = expected_columns - actual_columns

    unexpected_columns = actual_columns - expected_columns

    if missing_columns:
        raise WeatherSchemaError(f"Missing columns: {sorted(missing_columns)}.")

    if unexpected_columns:
        raise WeatherSchemaError(f"Unexpected columns: {sorted(unexpected_columns)}.")


def cast_columns(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """Convert columns to the expected data types."""

    result = dataframe.copy()

    try:
        for field in WEATHER_SCHEMA:
            column = field.name

            if pa.types.is_string(field.type):
                result[column] = result[column].astype("string").str.strip()

            elif pa.types.is_floating(field.type):
                result[column] = pd.to_numeric(
                    result[column],
                    errors="raise",
                ).astype("Float64")

            elif pa.types.is_date32(field.type):
                result[column] = pd.to_datetime(
                    result[column],
                    format="%Y-%m-%d",
                    errors="raise",
                ).dt.date

            elif pa.types.is_timestamp(field.type):
                result[column] = pd.to_datetime(
                    result[column],
                    errors="raise",
                    utc=True,
                ).dt.floor("us")

    except (
        ValueError,
        TypeError,
        OverflowError,
    ) as exc:
        raise WeatherSchemaError("Unable to cast weather columns.") from exc

    return result[WEATHER_SCHEMA.names]


def validate_schema(
    dataframe: pd.DataFrame,
) -> None:
    """Validate structural schema requirements."""

    validate_input_columns(dataframe)

    if list(dataframe.columns) != WEATHER_SCHEMA.names:
        raise WeatherSchemaError("Unexpected column order.")

    for field in WEATHER_SCHEMA:
        if not field.nullable and dataframe[field.name].isna().any():
            raise WeatherSchemaError(
                f"Missing values in non-nullable column: {field.name}."
            )

    if dataframe.duplicated(subset=WEATHER_KEY).any():
        raise WeatherSchemaError("Duplicate grid-date combinations.")

    try:
        table = pa.Table.from_pandas(
            dataframe,
            schema=WEATHER_SCHEMA,
            preserve_index=False,
            safe=True,
        )

        table.validate(full=True)

    except (
        pa.ArrowException,
        ValueError,
        TypeError,
    ) as exc:
        raise WeatherSchemaError("Weather data does not match Arrow schema.") from exc


def validate_weather_values(
    dataframe: pd.DataFrame,
) -> None:
    """Validate physical and semantic weather values."""

    string_columns = [
        "grid_id",
        "weather_model",
        "timezone",
        "extraction_source",
    ]

    for column in string_columns:
        if dataframe[column].str.strip().eq("").any():
            raise WeatherSchemaError(f"Empty string in column: {column}.")

    numeric_columns = [
        field.name for field in WEATHER_SCHEMA if pa.types.is_floating(field.type)
    ]

    for column in numeric_columns:
        values = dataframe[column].dropna().to_numpy(dtype=float)

        if not np.isfinite(values).all():
            raise WeatherSchemaError(f"Non-finite values in column: {column}.")

    coordinate_ranges = {
        "requested_latitude": (-90, 90),
        "requested_longitude": (-180, 180),
        "latitude": (-90, 90),
        "longitude": (-180, 180),
    }

    for column, bounds in coordinate_ranges.items():
        if not dataframe[column].between(*bounds).all():
            raise WeatherSchemaError(f"Invalid coordinates in {column}.")

    temperatures = dataframe["temperature_2m_mean"].dropna()

    if not temperatures.between(-90, 60).all():
        raise WeatherSchemaError("Implausible temperature values.")

    non_negative_columns = [
        "precipitation_sum",
        "wind_speed_10m_max",
    ]

    for column in non_negative_columns:
        if dataframe[column].dropna().lt(0).any():
            raise WeatherSchemaError(f"Negative values in column: {column}.")

    if not dataframe["extraction_source"].eq("open_meteo_archive").all():
        raise WeatherSchemaError("Unexpected weather extraction source.")


def validate_coverage(
    dataframe: pd.DataFrame,
    expected_grid_ids: set[str],
    start_date: date,
    end_date: date,
) -> None:
    """Validate complete grid-date coverage."""

    if start_date > end_date:
        raise WeatherSchemaError("Invalid date range.")

    expected_dates = set(
        pd.date_range(
            start_date,
            end_date,
            freq="D",
        ).date
    )

    expected_keys = {
        (grid_id, weather_date)
        for grid_id in expected_grid_ids
        for weather_date in expected_dates
    }

    actual_keys = set(
        dataframe[WEATHER_KEY].itertuples(
            index=False,
            name=None,
        )
    )

    missing_keys = expected_keys - actual_keys

    unexpected_keys = actual_keys - expected_keys

    if missing_keys or unexpected_keys:
        raise WeatherSchemaError(
            "Incomplete or unexpected weather coverage. "
            f"Missing combinations: {len(missing_keys)}. "
            f"Unexpected combinations: "
            f"{len(unexpected_keys)}."
        )


def normalize_weather(
    dataframe: pd.DataFrame,
    expected_grid_ids: set[str],
    start_date: date,
    end_date: date,
) -> pd.DataFrame:
    """Normalize and validate daily weather data."""

    validate_input_columns(dataframe)

    normalized = cast_columns(dataframe)

    validate_schema(normalized)

    validate_weather_values(normalized)

    validate_coverage(
        dataframe=normalized,
        expected_grid_ids=expected_grid_ids,
        start_date=start_date,
        end_date=end_date,
    )

    missing_values = normalized[list(WEATHER_VARIABLES)].isna().sum()

    for column, count in missing_values.items():
        if count > 0:
            logger.warning(
                "Missing weather values in %s: %s",
                column,
                count,
            )

    table = pa.Table.from_pandas(
        normalized,
        schema=WEATHER_SCHEMA,
        preserve_index=False,
        safe=True,
    )

    return table.to_pandas(
        types_mapper=pd.ArrowDtype,
    )
