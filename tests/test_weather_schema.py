from datetime import UTC, date, datetime

import pandas as pd
import pyarrow as pa
import pytest

from best_bird_pipeline.extract.open_meteo_schema import (
    WEATHER_SCHEMA,
    WeatherSchemaError,
    create_empty_dataframe,
    normalize_weather,
    validate_schema,
)

START_DATE = date(2025, 6, 1)
END_DATE = date(2025, 6, 3)

GRID_IDS = {"Grid_A", "Grid_B"}


@pytest.fixture
def weather_data():

    records = []

    for grid_id in sorted(GRID_IDS):
        for weather_date in pd.date_range(
            START_DATE,
            END_DATE,
        ).date:
            records.append(
                {
                    "grid_id": grid_id,
                    "weather_date": weather_date,
                    "requested_latitude": 53.55,
                    "requested_longitude": 10.0,
                    "latitude": 53.50,
                    "longitude": 10.0,
                    "elevation": 15.0,
                    "temperature_2m_mean": 18.5,
                    "precipitation_sum": 2.0,
                    "wind_speed_10m_max": 15.0,
                    "weather_model": "era5",
                    "timezone": "Europe/Berlin",
                    "extraction_source": "open_meteo_archive",
                    "extracted_at": datetime(
                        2026,
                        12,
                        1,
                        tzinfo=UTC,
                    ),
                }
            )

    return pd.DataFrame(records)


def normalize(dataframe):

    return normalize_weather(
        dataframe=dataframe,
        expected_grid_ids=GRID_IDS,
        start_date=START_DATE,
        end_date=END_DATE,
    )


def test_normalize_weather(weather_data):

    result = normalize(weather_data)

    assert len(result) == 6

    assert list(result.columns) == (WEATHER_SCHEMA.names)

    assert result["grid_id"].nunique() == 2

    assert result["weather_date"].nunique() == 3


def test_arrow_data_types(weather_data):

    result = normalize(weather_data)

    for field in WEATHER_SCHEMA:
        assert result[field.name].dtype == (pd.ArrowDtype(field.type))


def test_empty_dataframe():

    result = create_empty_dataframe()

    assert result.empty

    assert list(result.columns) == (WEATHER_SCHEMA.names)

    for field in WEATHER_SCHEMA:
        assert result[field.name].dtype == (pd.ArrowDtype(field.type))


def test_column_order_is_normalized(weather_data):

    reversed_columns = weather_data.columns[::-1]

    result = normalize(weather_data[reversed_columns])

    assert list(result.columns) == (WEATHER_SCHEMA.names)


def test_numeric_strings_are_cast(weather_data):

    weather_data["temperature_2m_mean"] = "18.5"

    result = normalize(weather_data)

    assert result["temperature_2m_mean"].eq(18.5).all()


def test_string_dates_are_cast(weather_data):

    weather_data["weather_date"] = weather_data["weather_date"].astype(str)

    result = normalize(weather_data)

    assert result["weather_date"].iloc[0] == (START_DATE)


@pytest.mark.parametrize(
    "column",
    [
        "temperature_2m_mean",
        "precipitation_sum",
        "wind_speed_10m_max",
        "elevation",
    ],
)
def test_nullable_values(
    weather_data,
    column,
):

    weather_data.loc[0, column] = None

    result = normalize(weather_data)

    assert pd.isna(result[column].iloc[0])


def test_all_weather_values_missing(weather_data):

    weather_data["temperature_2m_mean"] = None

    result = normalize(weather_data)

    assert result["temperature_2m_mean"].isna().all()

    assert result["temperature_2m_mean"].dtype == (pd.ArrowDtype(pa.float64()))


def test_missing_values_are_logged(
    weather_data,
    caplog,
):

    weather_data.loc[0, "precipitation_sum"] = None

    normalize(weather_data)

    assert "Missing weather values in precipitation_sum" in caplog.text


def test_missing_column(weather_data):

    weather_data = weather_data.drop(columns=["precipitation_sum"])

    with pytest.raises(
        WeatherSchemaError,
        match="Missing columns",
    ):
        normalize(weather_data)


def test_unexpected_column(weather_data):

    weather_data["unexpected_column"] = 1

    with pytest.raises(
        WeatherSchemaError,
        match="Unexpected columns",
    ):
        normalize(weather_data)


def test_duplicate_column_names(weather_data):

    weather_data = pd.concat(
        [
            weather_data,
            weather_data[["grid_id"]],
        ],
        axis=1,
    )

    with pytest.raises(
        WeatherSchemaError,
        match="Duplicate column names",
    ):
        normalize(weather_data)


def test_duplicate_keys(weather_data):

    weather_data = pd.concat(
        [
            weather_data,
            weather_data.iloc[[0]],
        ],
        ignore_index=True,
    )

    with pytest.raises(
        WeatherSchemaError,
        match="Duplicate grid-date",
    ):
        normalize(weather_data)


@pytest.mark.parametrize(
    "column",
    [
        "grid_id",
        "weather_date",
        "requested_latitude",
        "requested_longitude",
        "latitude",
        "longitude",
        "weather_model",
        "timezone",
        "extraction_source",
        "extracted_at",
    ],
)
def test_missing_required_values(
    weather_data,
    column,
):

    weather_data.loc[0, column] = None

    with pytest.raises(
        WeatherSchemaError,
        match="Missing values",
    ):
        normalize(weather_data)


def test_invalid_numeric_value(weather_data):

    weather_data["precipitation_sum"] = "invalid"

    with pytest.raises(
        WeatherSchemaError,
        match="Unable to cast",
    ):
        normalize(weather_data)


def test_invalid_date(weather_data):

    weather_data["weather_date"] = "invalid"

    with pytest.raises(
        WeatherSchemaError,
        match="Unable to cast",
    ):
        normalize(weather_data)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("requested_latitude", 91.0),
        ("requested_latitude", -91.0),
        ("requested_longitude", 181.0),
        ("requested_longitude", -181.0),
        ("latitude", 91.0),
        ("longitude", 181.0),
    ],
)
def test_invalid_coordinates(
    weather_data,
    column,
    value,
):

    weather_data.loc[0, column] = value

    with pytest.raises(
        WeatherSchemaError,
        match="Invalid coordinates",
    ):
        normalize(weather_data)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("temperature_2m_mean", 61.0),
        ("temperature_2m_mean", -91.0),
        ("precipitation_sum", -1.0),
        ("wind_speed_10m_max", -1.0),
    ],
)
def test_implausible_weather_values(
    weather_data,
    column,
    value,
):

    weather_data.loc[0, column] = value

    with pytest.raises(WeatherSchemaError):
        normalize(weather_data)


@pytest.mark.parametrize(
    "column",
    [
        "temperature_2m_mean",
        "precipitation_sum",
        "wind_speed_10m_max",
        "elevation",
    ],
)
def test_non_finite_values(
    weather_data,
    column,
):

    weather_data.loc[0, column] = float("inf")

    with pytest.raises(
        WeatherSchemaError,
        match="Non-finite values",
    ):
        normalize(weather_data)


def test_negative_temperature_is_allowed(weather_data):

    weather_data.loc[0, "temperature_2m_mean"] = -5.0

    result = normalize(weather_data)

    assert result["temperature_2m_mean"].iloc[0] == -5.0


def test_negative_elevation_is_allowed(weather_data):

    weather_data.loc[0, "elevation"] = -10.0

    result = normalize(weather_data)

    assert result["elevation"].iloc[0] == -10.0


@pytest.mark.parametrize(
    "column",
    [
        "grid_id",
        "weather_model",
        "timezone",
        "extraction_source",
    ],
)
def test_empty_strings(
    weather_data,
    column,
):

    weather_data.loc[0, column] = "   "

    with pytest.raises(
        WeatherSchemaError,
        match="Empty string",
    ):
        normalize(weather_data)


def test_invalid_extraction_source(weather_data):

    weather_data["extraction_source"] = "unknown"

    with pytest.raises(
        WeatherSchemaError,
        match="Unexpected weather extraction source",
    ):
        normalize(weather_data)


def test_missing_grid_date_combination(weather_data):

    weather_data = weather_data.iloc[:-1]

    with pytest.raises(
        WeatherSchemaError,
        match="Missing combinations: 1",
    ):
        normalize(weather_data)


def test_unexpected_grid(weather_data):

    weather_data.loc[0, "grid_id"] = "Grid_C"

    with pytest.raises(
        WeatherSchemaError,
        match="Unexpected combinations: 1",
    ):
        normalize(weather_data)


def test_unexpected_date(weather_data):

    weather_data.loc[0, "weather_date"] = date(2025, 7, 1)

    with pytest.raises(
        WeatherSchemaError,
        match="Unexpected combinations: 1",
    ):
        normalize(weather_data)


def test_invalid_date_range(weather_data):

    with pytest.raises(
        WeatherSchemaError,
        match="Invalid date range",
    ):
        normalize_weather(
            dataframe=weather_data,
            expected_grid_ids=GRID_IDS,
            start_date=END_DATE,
            end_date=START_DATE,
        )


def test_empty_expected_coverage():

    result = normalize_weather(
        dataframe=create_empty_dataframe(),
        expected_grid_ids=set(),
        start_date=START_DATE,
        end_date=END_DATE,
    )

    assert result.empty


def test_empty_dataframe_with_expected_grids():

    with pytest.raises(
        WeatherSchemaError,
        match="Missing combinations: 6",
    ):
        normalize(create_empty_dataframe())


def test_validate_normalized_schema(weather_data):

    result = normalize(weather_data)

    validate_schema(result)
