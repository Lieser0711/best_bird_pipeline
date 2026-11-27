"""Unit tests for S3 storage operations."""

from pathlib import Path
from unittest.mock import Mock

import boto3
import pandas as pd
import pyarrow as pa
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws
from pandas.testing import assert_frame_equal

from best_bird_pipeline.storage.s3 import S3Storage


@pytest.fixture
def storage():
    """Create an isolated mocked S3 bucket."""

    with mock_aws():
        client = boto3.client(
            "s3",
            region_name="eu-central-1",
        )

        bucket_name = "test-birdwatching-bucket"

        client.create_bucket(
            Bucket=bucket_name,
            CreateBucketConfiguration={"LocationConstraint": "eu-central-1"},
        )

        yield S3Storage(
            bucket_name=bucket_name,
            client=client,
        )


def test_object_exists_false(storage):
    """Return False for a missing object."""

    assert storage.object_exists("missing.txt") is False


def test_object_exists_true(storage):
    """Return True for an existing object."""

    storage.write_bytes(
        data=b"test",
        key="example.txt",
    )

    assert storage.object_exists("example.txt") is True


def test_write_and_read_bytes(storage):
    """Preserve binary data during a round trip."""

    original = b"Hello S3"

    storage.write_bytes(
        data=original,
        key="test.txt",
    )

    result = storage.read_bytes("test.txt")

    assert result == original


def test_list_objects(storage):
    """Return only objects matching the requested prefix."""

    storage.write_bytes(b"a", "raw/gbif/a.txt")
    storage.write_bytes(b"b", "raw/gbif/b.txt")
    storage.write_bytes(b"c", "raw/weather/c.txt")

    result = storage.list_objects(prefix="raw/gbif/")

    assert sorted(result) == [
        "raw/gbif/a.txt",
        "raw/gbif/b.txt",
    ]


def test_list_objects_empty(storage):
    """Return an empty list for an unmatched prefix."""

    assert storage.list_objects("missing/") == []


def test_write_and_read_parquet(storage):
    """Preserve DataFrame values and types."""

    original = pd.DataFrame(
        {
            "gbifID": [1001, 1002],
            "species": ["Grus grus", "Parus major"],
            "individualCount": [5, 2],
        }
    )

    key = "raw/gbif/year=2025/month=01/test.parquet"

    storage.write_parquet(original, key)

    result = storage.read_parquet(key)

    expected = pa.Table.from_pandas(
        original,
        preserve_index=False,
    ).to_pandas(
        types_mapper=pd.ArrowDtype,
        ignore_metadata=True,
    )

    assert_frame_equal(expected, result)


def test_empty_parquet(storage):
    """Support empty DataFrames with defined column types."""

    original = pd.DataFrame(
        {
            "gbifID": pd.Series(dtype="int64"),
            "species": pd.Series(dtype="string"),
        }
    )

    storage.write_parquet(
        original,
        "empty.parquet",
    )

    result = storage.read_parquet("empty.parquet")

    expected = pa.Table.from_pandas(
        original,
        preserve_index=False,
    ).to_pandas(
        types_mapper=pd.ArrowDtype,
        ignore_metadata=True,
    )

    assert_frame_equal(expected, result)


def test_parquet_with_list_column(storage):
    """Preserve Arrow list columns during a Parquet roundtrip."""

    original = pd.DataFrame(
        {
            "gbifID": ["1001", "1002", "1003"],
            "issues": pd.Series(
                [
                    ["COORDINATE_ROUNDED"],
                    [],
                    None,
                ],
                dtype=pd.ArrowDtype(
                    pa.list_(pa.string())
                ),
            ),
        }
    ).convert_dtypes(dtype_backend="pyarrow")

    key = "test_list_column.parquet"

    storage.write_parquet(original, key)

    result = storage.read_parquet(key)

    assert_frame_equal(original, result)


def test_write_and_read_json(storage):
    """Preserve JSON metadata during a round trip."""

    original = {
        "source": "gbif",
        "record_count": 1500,
        "species": "Weißstorch",
        "success": True,
    }

    storage.write_json(
        original,
        "metadata/test.json",
    )

    result = storage.read_json("metadata/test.json")

    assert result == original


def test_read_json_invalid_type(storage):
    """Reject JSON data that is not a dictionary."""

    storage.write_bytes(
        data=b"[1, 2, 3]",
        key="invalid.json",
        content_type="application/json",
    )

    with pytest.raises(TypeError, match="Expected a JSON object"):
        storage.read_json("invalid.json")


def test_upload_and_download_file(
    storage,
    tmp_path: Path,
):
    """Upload and download a local file."""

    source = tmp_path / "source.txt"
    source.write_text(
        "Birdwatching data",
        encoding="utf-8",
    )

    storage.upload_file(
        file_path=source,
        key="files/example.txt",
    )

    destination = tmp_path / "downloads" / "result.txt"

    storage.download_file(
        key="files/example.txt",
        file_path=destination,
    )

    assert destination.read_text(encoding="utf-8") == "Birdwatching data"


def test_access_denied_is_not_missing_object():
    """Do not hide AWS permission errors."""

    client = Mock()

    client.head_object.side_effect = ClientError(
        {
            "Error": {
                "Code": "403",
                "Message": "Access Denied",
            }
        },
        "HeadObject",
    )

    storage = S3Storage(
        bucket_name="test-bucket",
        client=client,
    )

    with pytest.raises(ClientError):
        storage.object_exists("example.txt")
