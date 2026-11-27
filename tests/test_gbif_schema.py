"""Unit tests for GBIF schema normalization."""

from datetime import date

import pandas as pd
import pyarrow.parquet as pq
import pytest

from best_bird_pipeline.extract.gbif_schema import (
    GBIF_SCHEMA,
    GBIFSchemaError,
    create_empty_dataframe,
    derive_observation_date,
    normalize_batch,
    normalize_issues,
    normalize_occurrences,
    normalize_recorded_by,
    normalize_search,
    validate_schema,
)

TEST_DATE = date(2025, 6, 15)


@pytest.fixture
def search_data():
    """Provide sample Search API observations."""

    return pd.DataFrame(
        {
            "key": [1001, 1002],
            "gbifID": [1001, 1002],
            "speciesKey": [123, 456],
            "species": ["Grus grus", "Parus major"],
            "year": [2025, 2025],
            "month": [6, 6],
            "day": [15, 15],
            "eventDate": [
                "2025-06-15T00:00:00",
                "2025-06-15T00:00:00",
            ],
            "decimalLatitude": [53.5, 52.5],
            "decimalLongitude": [10.0, 11.0],
            "individualCount": [5, None],
            "recordedBy": ["obsr2|obsr1", None],
            "issues": [["ISSUE_B", "ISSUE_A"], []],
        }
    )


@pytest.fixture
def batch_data():
    """Provide sample Batch API observations."""

    return pd.DataFrame(
        {
            "gbifID": ["1001", "1002"],
            "speciesKey": ["123", "456"],
            "species": ["Grus grus", "Parus major"],
            "year": ["2025", "2025"],
            "month": ["6", "6"],
            "day": ["15", "15"],
            "eventDate": ["2025-06-15", "2025-06-15"],
            "decimalLatitude": ["53.5", "52.5"],
            "decimalLongitude": ["10.0", "11.0"],
            "individualCount": ["5", pd.NA],
            "recordedBy": ["obsr1;obsr2", pd.NA],
            "issue": ["ISSUE_A;ISSUE_B", pd.NA],
        },
        dtype="string",
    )


def test_unknown_extraction_source(search_data):
    """Reject unsupported extraction sources."""

    with pytest.raises(
        GBIFSchemaError,
        match="Unknown extraction source",
    ):
        normalize_occurrences(
            search_data,
            source="unknown",
            start_date=TEST_DATE,
            end_date=TEST_DATE,
        )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("obsr2|obsr1", "obsr1;obsr2"),
        ("obsr1;obsr2", "obsr1;obsr2"),
        ("obsr1;obsr1", "obsr1"),
        (" obsr1 ; obsr2 ", "obsr1;obsr2"),
        (pd.NA, None),
        ("", None),
    ],
)
def test_normalize_recorded_by(value, expected):
    assert normalize_recorded_by(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (["B", "A"], ["A", "B"]),
        ("B;A", ["A", "B"]),
        ("A;A", ["A"]),
        (pd.NA, []),
        ([], []),
        ("", []),
    ],
)
def test_normalize_issues(value, expected):
    assert normalize_issues(value) == expected


def test_derive_observation_date():

    dataframe = pd.DataFrame(
        {
            "year": ["2025", "2025", "2025", "2025"],
            "month": ["6", pd.NA, "2", "6"],
            "day": ["15", pd.NA, "30", "15.5"],
        },
        dtype="string",
    )

    result = derive_observation_date(dataframe)

    assert result.iloc[0] == pd.Timestamp("2025-06-15")
    assert result.iloc[1:].isna().all()


def test_create_empty_dataframe():

    result = create_empty_dataframe()

    assert result.empty
    assert list(result.columns) == GBIF_SCHEMA.names

    table = validate_schema(result)

    assert table.schema.equals(
        GBIF_SCHEMA,
        check_metadata=False,
    )


def test_normalize_search(search_data):

    result = normalize_search(
        search_data,
        observation_date=TEST_DATE,
    )

    assert len(result) == 2

    assert list(result.columns) == GBIF_SCHEMA.names

    assert result["gbifID"].tolist() == ["1001", "1002"]

    assert result["recordedBy"].iloc[0] == ("obsr1;obsr2")

    assert result["extraction_source"].eq("gbif_search").all()

    assert result["download_key"].isna().all()


def test_normalize_batch(batch_data):

    result = normalize_batch(
        batch_data,
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        download_key="test-key",
    )

    assert len(result) == 2

    assert result["extraction_source"].eq("gbif_batch").all()

    assert result["download_key"].eq("test-key").all()

    assert result["issues"].iloc[0] == [
        "ISSUE_A",
        "ISSUE_B",
    ]


def test_search_batch_schema_match(
    search_data,
    batch_data,
):

    search = normalize_search(
        search_data,
        observation_date=TEST_DATE,
    )

    batch = normalize_batch(
        batch_data,
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        download_key="test-key",
    )

    assert list(search.columns) == list(batch.columns)

    assert search.dtypes.equals(batch.dtypes)

    search_table = validate_schema(search)
    batch_table = validate_schema(batch)

    assert search_table.schema.equals(
        batch_table.schema,
        check_metadata=False,
    )


def test_search_batch_values_match(
    search_data,
    batch_data,
):

    search = normalize_search(
        search_data,
        observation_date=TEST_DATE,
    )

    batch = normalize_batch(
        batch_data,
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        download_key="test-key",
    )

    columns = [
        "gbifID",
        "speciesKey",
        "observation_date",
        "individualCount",
        "recordedBy",
        "issues",
    ]

    pd.testing.assert_frame_equal(
        search[columns],
        batch[columns],
    )


def test_missing_required_column(search_data):

    search_data = search_data.drop(columns=["speciesKey"])

    with pytest.raises(
        GBIFSchemaError,
        match="Missing required columns",
    ):
        normalize_search(search_data, TEST_DATE)


def test_missing_optional_columns(search_data):
    """Fill missing optional columns with null values."""

    search_data = search_data.drop(columns=["recordedBy", "issues", "individualCount"])

    result = normalize_search(search_data, TEST_DATE)

    assert list(result.columns) == GBIF_SCHEMA.names

    assert result["recordedBy"].isna().all()
    assert result["issues"].isna().all()
    assert result["individualCount"].isna().all()


@pytest.mark.parametrize(
    ("source", "expected_error"),
    [
        ("search", "Duplicate Search API columns"),
        ("batch", "Duplicate Batch API columns"),
        ("common", "Duplicate input column names"),
    ],
)
def test_duplicate_input_columns(
    search_data,
    batch_data,
    source,
    expected_error,
):
    """Reject duplicate column names."""

    dataframe = batch_data if source == "batch" else search_data

    dataframe = pd.concat(
        [dataframe, dataframe[["gbifID"]]],
        axis=1,
    )

    with pytest.raises(
        GBIFSchemaError,
        match=expected_error,
    ):
        if source == "search":
            normalize_search(dataframe, TEST_DATE)

        elif source == "batch":
            normalize_batch(
                dataframe,
                TEST_DATE,
                TEST_DATE,
                "test-key",
            )

        else:
            normalize_occurrences(
                dataframe,
                source="gbif_search",
                start_date=TEST_DATE,
                end_date=TEST_DATE,
            )


@pytest.mark.parametrize(
    "column",
    ["gbifID", "speciesKey"],
)
def test_missing_required_values(search_data, column):
    """Reject missing values in required columns."""

    search_data[column] = search_data[column].astype("Int64")
    search_data.loc[0, column] = pd.NA

    if column == "gbifID":
        search_data = search_data.drop(columns=["key"])

    with pytest.raises(
        GBIFSchemaError,
        match=f"Missing values in {column}",
    ):
        normalize_search(search_data, TEST_DATE)


@pytest.mark.parametrize("value", ["", " ", "   "])
def test_empty_gbif_ids(search_data, value):
    """Reject empty or whitespace-only GBIF IDs."""

    search_data = search_data.drop(columns=["key"])
    search_data["gbifID"] = search_data["gbifID"].astype("string")
    search_data.loc[0, "gbifID"] = value

    with pytest.raises(
        GBIFSchemaError,
        match="Empty GBIF IDs",
    ):
        normalize_search(search_data, TEST_DATE)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("speciesKey", "invalid"),
        ("individualCount", "many"),
        ("decimalLatitude", "unknown"),
        ("lastInterpreted", "invalid-date"),
    ],
)
def test_invalid_column_types(batch_data, column, value):
    """Reject values incompatible with the expected data type."""

    batch_data[column] = value

    with pytest.raises(
        GBIFSchemaError,
        match="Failed to cast columns",
    ):
        normalize_batch(
            batch_data,
            TEST_DATE,
            TEST_DATE,
            "test-key",
        )


def test_invalid_arrow_schema(search_data):
    """Reject data incompatible with the Arrow schema."""

    dataframe = normalize_search(search_data, TEST_DATE)

    dataframe["speciesKey"] = "invalid"

    with pytest.raises(
        GBIFSchemaError,
        match="Data does not match the GBIF Arrow schema",
    ):
        validate_schema(dataframe)


def test_duplicate_ids(search_data):

    search_data["gbifID"] = [1001, 1001]
    search_data["key"] = [1001, 1001]

    with pytest.raises(
        GBIFSchemaError,
        match="Duplicate GBIF IDs",
    ):
        normalize_search(search_data, TEST_DATE)


def test_normalize_search_key_only(search_data):
    """Use key as GBIF ID when gbifID is absent."""

    search_data = search_data.drop(columns=["gbifID"])

    result = normalize_search(search_data, TEST_DATE)

    assert result["gbifID"].tolist() == ["1001", "1002"]
    assert "key" not in result.columns


def test_conflicting_ids(search_data):

    search_data["key"] = [9999, 1002]

    with pytest.raises(
        GBIFSchemaError,
        match="GBIF ID and key do not match",
    ):
        normalize_search(search_data, TEST_DATE)


def test_conflicting_issue_columns(batch_data):
    """Reject ambiguous issue representations."""

    batch_data["issues"] = batch_data["issue"]

    with pytest.raises(
        GBIFSchemaError,
        match="Both issue and issues columns exist",
    ):
        normalize_batch(
            batch_data,
            TEST_DATE,
            TEST_DATE,
            "test-key",
        )


def test_invalid_date(batch_data):

    batch_data.loc[0, "day"] = pd.NA

    with pytest.raises(
        GBIFSchemaError,
        match="invalid observation dates",
    ):
        normalize_batch(
            batch_data,
            TEST_DATE,
            TEST_DATE,
            "test-key",
        )


def test_date_outside_range(batch_data):

    batch_data.loc[0, "day"] = "16"

    with pytest.raises(
        GBIFSchemaError,
        match="outside the requested date range",
    ):
        normalize_batch(
            batch_data,
            TEST_DATE,
            TEST_DATE,
            "test-key",
        )


def test_invalid_extraction_date_range(batch_data):
    """Reject reversed extraction date ranges."""

    with pytest.raises(
        GBIFSchemaError,
        match="Invalid extraction date range",
    ):
        normalize_batch(
            batch_data,
            start_date=date(2025, 6, 16),
            end_date=TEST_DATE,
            download_key="test-key",
        )


def test_empty_search():

    result = normalize_search(
        pd.DataFrame(),
        TEST_DATE,
    )

    assert result.empty
    assert list(result.columns) == GBIF_SCHEMA.names


def test_empty_batch():

    result = normalize_batch(
        pd.DataFrame(),
        TEST_DATE,
        TEST_DATE,
        "test-key",
    )

    assert result.empty
    assert list(result.columns) == GBIF_SCHEMA.names


def test_validate_schema_duplicate_columns(search_data):
    """Reject duplicate columns during schema validation."""

    dataframe = normalize_search(search_data, TEST_DATE)

    dataframe = pd.concat(
        [dataframe, dataframe[["gbifID"]]],
        axis=1,
    )

    with pytest.raises(
        GBIFSchemaError,
        match="Duplicate column names detected",
    ):
        validate_schema(dataframe)


def test_validate_schema_column_order(search_data):
    """Reject an unexpected column order."""

    dataframe = normalize_search(search_data, TEST_DATE)

    dataframe = dataframe[dataframe.columns[::-1]]

    with pytest.raises(
        GBIFSchemaError,
        match="Unexpected columns or column order",
    ):
        validate_schema(dataframe)


def test_parquet_roundtrip(search_data, tmp_path):
    """Preserve schema, data types and values in Parquet."""

    result = normalize_search(
        search_data,
        TEST_DATE,
    )

    path = tmp_path / "observations.parquet"

    result.to_parquet(
        path,
        engine="pyarrow",
        index=False,
        schema=GBIF_SCHEMA,
    )

    loaded = pd.read_parquet(
        path,
        dtype_backend="pyarrow",
    )

    table = pq.read_table(path)

    assert table.schema.equals(
        GBIF_SCHEMA,
        check_metadata=False,
    )

    pd.testing.assert_frame_equal(
        result,
        loaded,
    )


@pytest.mark.parametrize("download_key", [None, ""])
def test_missing_batch_download_key(batch_data, download_key):
    """Require a download key for batch observations."""

    with pytest.raises(
        GBIFSchemaError,
        match="A batch download key is required",
    ):
        normalize_occurrences(
            batch_data,
            source="gbif_batch",
            start_date=TEST_DATE,
            end_date=TEST_DATE,
            download_key=download_key,
        )
