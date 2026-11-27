"""Unit tests for GBIF availability schemas."""

from datetime import UTC, date, datetime

import pandas as pd
import pyarrow as pa
import pytest

from best_bird_pipeline.extract.availability_schema import (
    AVAILABILITY_COUNTS_SCHEMA,
    AVAILABILITY_PERIODS_SCHEMA,
    COUNTS_KEY,
    AvailabilitySchemaError,
    create_empty_dataframe,
    normalize_counts,
    normalize_periods,
    validate_schema,
)

SNAPSHOT_DATE = date(2026, 11, 27)
EXTRACTED_AT = datetime(2026, 11, 27, 8, 0, tzinfo=UTC)
PERIOD_DATE = date(2026, 11, 25)
CONFIG_HASH = "test-config-hash"


@pytest.fixture
def counts_data():
    """Create valid dataset-level availability data."""

    return pd.DataFrame(
        [
            {
                "snapshot_date": SNAPSHOT_DATE,
                "extracted_at": EXTRACTED_AT,
                "granularity": "daily",
                "period_start": PERIOD_DATE,
                "period_end": PERIOD_DATE,
                "dataset_key": "dataset-1",
                "observation_count": 150,
                "config_hash": CONFIG_HASH,
            },
            {
                "snapshot_date": SNAPSHOT_DATE,
                "extracted_at": EXTRACTED_AT,
                "granularity": "daily",
                "period_start": PERIOD_DATE,
                "period_end": PERIOD_DATE,
                "dataset_key": "dataset-2",
                "observation_count": 50,
                "config_hash": CONFIG_HASH,
            },
        ]
    )


@pytest.fixture
def periods_data():
    """Create valid period-level availability data."""

    return pd.DataFrame(
        [
            {
                "snapshot_date": SNAPSHOT_DATE,
                "extracted_at": EXTRACTED_AT,
                "granularity": "daily",
                "period_start": PERIOD_DATE,
                "period_end": PERIOD_DATE,
                "total_observation_count": 200,
                "dataset_count": 2,
                "config_hash": CONFIG_HASH,
            }
        ]
    )


def test_normalize_counts(counts_data):
    result = normalize_counts(counts_data)

    assert len(result) == 2
    assert result.columns.tolist() == (AVAILABILITY_COUNTS_SCHEMA.names)
    assert result["observation_count"].sum() == 200
    assert result["dataset_key"].is_unique

    assert result["snapshot_date"].eq(SNAPSHOT_DATE).all()
    assert result["granularity"].eq("daily").all()

    assert all(isinstance(dtype, pd.ArrowDtype) for dtype in result.dtypes)


def test_normalize_periods(periods_data):
    result = normalize_periods(periods_data)

    assert len(result) == 1
    assert result.columns.tolist() == (AVAILABILITY_PERIODS_SCHEMA.names)

    assert result["total_observation_count"].iloc[0] == 200
    assert result["dataset_count"].iloc[0] == 2

    assert all(isinstance(dtype, pd.ArrowDtype) for dtype in result.dtypes)


@pytest.mark.parametrize(
    "schema",
    [
        AVAILABILITY_COUNTS_SCHEMA,
        AVAILABILITY_PERIODS_SCHEMA,
    ],
)
def test_create_empty_dataframe(schema):
    result = create_empty_dataframe(schema)

    assert result.empty
    assert result.columns.tolist() == schema.names

    actual_schema = pa.Table.from_pandas(
        result,
        preserve_index=False,
    ).schema

    assert actual_schema.names == schema.names
    assert actual_schema.types == schema.types


def test_normalize_empty_counts():
    dataframe = create_empty_dataframe(AVAILABILITY_COUNTS_SCHEMA)

    result = normalize_counts(dataframe)

    assert result.empty
    assert result.columns.tolist() == (AVAILABILITY_COUNTS_SCHEMA.names)


def test_normalize_empty_periods():
    dataframe = create_empty_dataframe(AVAILABILITY_PERIODS_SCHEMA)

    result = normalize_periods(dataframe)

    assert result.empty
    assert result.columns.tolist() == (AVAILABILITY_PERIODS_SCHEMA.names)


def test_period_without_observations(periods_data):
    periods_data["total_observation_count"] = 0
    periods_data["dataset_count"] = 0

    result = normalize_periods(periods_data)

    assert len(result) == 1
    assert result["total_observation_count"].iloc[0] == 0
    assert result["dataset_count"].iloc[0] == 0


def test_missing_column(counts_data):
    dataframe = counts_data.drop(columns=["dataset_key"])

    with pytest.raises(
        AvailabilitySchemaError,
        match="DataFrame columns do not match schema",
    ):
        normalize_counts(dataframe)


def test_wrong_column_order(counts_data):
    dataframe = counts_data[counts_data.columns[::-1]]

    with pytest.raises(
        AvailabilitySchemaError,
        match="DataFrame columns do not match schema",
    ):
        normalize_counts(dataframe)


def test_duplicate_column_names(counts_data):
    dataframe = pd.concat(
        [
            counts_data,
            counts_data[["dataset_key"]],
        ],
        axis=1,
    )

    with pytest.raises(
        AvailabilitySchemaError,
        match="Duplicate column names",
    ):
        normalize_counts(dataframe)


@pytest.mark.parametrize(
    "column",
    AVAILABILITY_COUNTS_SCHEMA.names,
)
def test_missing_required_count_values(
    counts_data,
    column,
):
    counts_data[column] = None

    with pytest.raises(
        AvailabilitySchemaError,
        match=f"Missing values in {column}",
    ):
        normalize_counts(counts_data)


@pytest.mark.parametrize(
    "column",
    AVAILABILITY_PERIODS_SCHEMA.names,
)
def test_missing_required_period_values(
    periods_data,
    column,
):
    periods_data[column] = None

    with pytest.raises(
        AvailabilitySchemaError,
        match=f"Missing values in {column}",
    ):
        normalize_periods(periods_data)


def test_duplicate_count_keys(counts_data):
    dataframe = pd.concat(
        [
            counts_data,
            counts_data.iloc[[0]],
        ],
        ignore_index=True,
    )

    with pytest.raises(
        AvailabilitySchemaError,
        match="Duplicate aggregation keys",
    ):
        normalize_counts(dataframe)


def test_duplicate_period_keys(periods_data):
    dataframe = pd.concat(
        [periods_data, periods_data],
        ignore_index=True,
    )

    with pytest.raises(
        AvailabilitySchemaError,
        match="Duplicate aggregation keys",
    ):
        normalize_periods(dataframe)


def test_same_dataset_different_snapshots(counts_data):
    additional_snapshot = counts_data.copy()

    additional_snapshot["snapshot_date"] = date(2026, 11, 28)

    additional_snapshot["extracted_at"] = datetime(2026, 11, 28, 8, 0, tzinfo=UTC)

    dataframe = pd.concat(
        [counts_data, additional_snapshot],
        ignore_index=True,
    )

    result = normalize_counts(dataframe)

    assert len(result) == 4


def test_same_dataset_different_configurations(counts_data):
    additional_config = counts_data.copy()
    additional_config["config_hash"] = "different-config"

    dataframe = pd.concat(
        [counts_data, additional_config],
        ignore_index=True,
    )

    result = normalize_counts(dataframe)

    assert len(result) == 4


def test_invalid_granularity(counts_data):
    counts_data["granularity"] = "weekly"

    with pytest.raises(
        AvailabilitySchemaError,
        match="Invalid granularity",
    ):
        normalize_counts(counts_data)


def test_invalid_observation_period(counts_data):
    counts_data["period_start"] = date(2026, 11, 26)
    counts_data["period_end"] = date(2026, 11, 25)

    with pytest.raises(
        AvailabilitySchemaError,
        match="Invalid observation period",
    ):
        normalize_counts(counts_data)


@pytest.mark.parametrize(
    "period_date",
    [
        date(2026, 11, 27),
        date(2026, 11, 28),
    ],
)
def test_period_not_before_snapshot(
    counts_data,
    period_date,
):
    counts_data["period_start"] = period_date
    counts_data["period_end"] = period_date

    with pytest.raises(
        AvailabilitySchemaError,
        match="Observation period must precede snapshot date",
    ):
        normalize_counts(counts_data)


def test_invalid_daily_period(counts_data):
    counts_data["period_start"] = date(2026, 11, 24)
    counts_data["period_end"] = date(2026, 11, 25)

    with pytest.raises(
        AvailabilitySchemaError,
        match="Daily periods must cover exactly one day",
    ):
        normalize_counts(counts_data)


def test_valid_monthly_period(counts_data):
    counts_data["granularity"] = "monthly"
    counts_data["period_start"] = date(2026, 10, 1)
    counts_data["period_end"] = date(2026, 10, 31)

    result = normalize_counts(counts_data)

    assert result["granularity"].eq("monthly").all()
    assert len(result) == 2


def test_negative_observation_count(counts_data):
    counts_data["observation_count"] = -1

    with pytest.raises(
        AvailabilitySchemaError,
        match="Observation counts must not be negative",
    ):
        normalize_counts(counts_data)


@pytest.mark.parametrize(
    "dataset_key",
    ["", " ", "   "],
)
def test_empty_dataset_key(counts_data, dataset_key):
    counts_data.loc[0, "dataset_key"] = dataset_key

    with pytest.raises(
        AvailabilitySchemaError,
        match="Dataset keys must not be empty",
    ):
        normalize_counts(counts_data)


def test_negative_total_count(periods_data):
    periods_data["total_observation_count"] = -1

    with pytest.raises(
        AvailabilitySchemaError,
        match="Total observation counts must not be negative",
    ):
        normalize_periods(periods_data)


def test_negative_dataset_count(periods_data):
    periods_data["dataset_count"] = -1

    with pytest.raises(
        AvailabilitySchemaError,
        match="Dataset counts must not be negative",
    ):
        normalize_periods(periods_data)


@pytest.mark.parametrize(
    "total_count,dataset_count",
    [
        (0, 2),
        (200, 0),
    ],
)
def test_inconsistent_period_counts(
    periods_data,
    total_count,
    dataset_count,
):
    periods_data["total_observation_count"] = total_count
    periods_data["dataset_count"] = dataset_count

    with pytest.raises(
        AvailabilitySchemaError,
        match="Inconsistent observation and dataset counts",
    ):
        normalize_periods(periods_data)


@pytest.mark.parametrize(
    "column,value",
    [
        ("observation_count", "invalid"),
        ("observation_count", 1.5),
        ("snapshot_date", "invalid-date"),
        ("extracted_at", "invalid-timestamp"),
    ],
)
def test_invalid_arrow_types(
    counts_data,
    column,
    value,
):
    counts_data[column] = value

    with pytest.raises(
        AvailabilitySchemaError,
        match="Failed to validate Arrow schema",
    ):
        normalize_counts(counts_data)


def test_validate_arrow_schema(counts_data):
    table = validate_schema(
        dataframe=counts_data,
        schema=AVAILABILITY_COUNTS_SCHEMA,
        unique_key=COUNTS_KEY,
    )

    assert isinstance(table, pa.Table)

    assert table.schema.equals(
        AVAILABILITY_COUNTS_SCHEMA,
        check_metadata=False,
    )


@pytest.mark.parametrize(
    "fixture_name,schema,normalizer",
    [
        (
            "counts_data",
            AVAILABILITY_COUNTS_SCHEMA,
            normalize_counts,
        ),
        (
            "periods_data",
            AVAILABILITY_PERIODS_SCHEMA,
            normalize_periods,
        ),
    ],
)
def test_parquet_roundtrip(
    request,
    tmp_path,
    fixture_name,
    schema,
    normalizer,
):
    dataframe = request.getfixturevalue(fixture_name)

    normalized = normalizer(dataframe)

    file_path = tmp_path / "availability.parquet"

    normalized.to_parquet(
        file_path,
        engine="pyarrow",
        index=False,
        schema=schema,
    )

    loaded = pd.read_parquet(
        file_path,
        engine="pyarrow",
        dtype_backend="pyarrow",
    )

    pd.testing.assert_frame_equal(
        normalized,
        loaded,
    )
