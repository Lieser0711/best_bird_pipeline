"""Unit tests for GBIF batch downloads."""

from datetime import date
from unittest.mock import Mock
from zipfile import ZipFile

import pandas as pd
import pytest

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.gbif_batch import (
    GBIFBatchAPI,
    GBIFBatchDownloadError,
    GBIFBatchTimeoutError,
)
from best_bird_pipeline.extract.gbif_client import (
    GBIFClient,
)

START_DATE = date(2025, 1, 1)
END_DATE = date(2025, 1, 31)

TAXON_KEYS = {
    "Grus grus": 1001,
    "Parus major": 1002,
}


@pytest.fixture
def settings():
    """Provide isolated settings."""

    return Settings(
        _env_file=None,
        s3_bucket_name="test-bucket",
        gbif_username="test-user",
        gbif_password="test-password",
        gbif_email="test@example.com",
        gbif_poll_interval_seconds=1,
        gbif_batch_timeout_seconds=10,
    )


@pytest.fixture
def client():
    """Provide a mocked GBIF client."""

    return Mock(spec=GBIFClient)


@pytest.fixture
def api(client, settings, monkeypatch):
    """Provide a Batch API without polling delays."""

    monkeypatch.setattr(
        "best_bird_pipeline.extract.gbif_batch.time.sleep",
        lambda seconds: None,
    )

    return GBIFBatchAPI(
        client=client,
        settings=settings,
    )


def test_build_predicate(api):
    """Build the correct download predicates."""

    result = api.build_predicate(
        START_DATE,
        END_DATE,
        TAXON_KEYS,
    )

    assert result["type"] == "and"

    predicates = result["predicates"]

    assert len(predicates) == 10

    for parameter in ["YEAR", "MONTH", "DAY"]:
        assert {
            "type": "isNotNull",
            "parameter": parameter,
        } in predicates

    assert {
        "type": "in",
        "key": "TAXON_KEY",
        "values": ["1001", "1002"],
    } in predicates

    assert {
        "type": "greaterThanOrEquals",
        "key": "EVENT_DATE",
        "value": "2025-01-01",
    } in predicates

    assert {
        "type": "lessThanOrEquals",
        "key": "EVENT_DATE",
        "value": "2025-01-31",
    } in predicates


def test_invalid_date_range(api):
    """Reject an invalid date range."""

    with pytest.raises(ValueError):
        api.build_predicate(
            END_DATE,
            START_DATE,
            TAXON_KEYS,
        )


def test_empty_taxon_keys(api):
    """Reject downloads without species filters."""

    with pytest.raises(ValueError):
        api.build_predicate(
            START_DATE,
            END_DATE,
            {},
        )


def test_build_payload(api):
    """Build an authenticated download payload."""

    result = api.build_payload(
        START_DATE,
        END_DATE,
        TAXON_KEYS,
    )

    assert result["creator"] == "test-user"
    assert result["format"] == "SIMPLE_CSV"
    assert result["sendNotification"] is False

    assert result["notificationAddresses"] == ["test@example.com"]


def test_submit_download(api, client):
    """Return the download key from GBIF."""

    client.post.return_value.text = "0001234-123456789\n"

    result = api.submit_download(
        START_DATE,
        END_DATE,
        TAXON_KEYS,
    )

    assert result == "0001234-123456789"

    assert client.post.call_args.kwargs["authenticated"] is True


def test_empty_download_key(api, client):
    """Reject an empty download key."""

    client.post.return_value.text = ""

    with pytest.raises(GBIFBatchDownloadError):
        api.submit_download(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
        )


def test_wait_for_download(api, client):
    """Poll until the download succeeds."""

    client.get_json.side_effect = [
        {"status": "PREPARING"},
        {"status": "RUNNING"},
        {
            "status": "SUCCEEDED",
            "downloadLink": ("https://api.gbif.org/example.zip"),
        },
    ]

    result = api.wait_for_download("test-key")

    assert result["status"] == "SUCCEEDED"
    assert client.get_json.call_count == 3


@pytest.mark.parametrize(
    "status",
    [
        "FAILED",
        "CANCELLED",
        "KILLED",
        "FILE_ERASED",
        "UNKNOWN",
    ],
)
def test_failed_download(api, client, status):
    """Reject failed or unknown download states."""

    client.get_json.return_value = {"status": status}

    with pytest.raises(GBIFBatchDownloadError):
        api.wait_for_download("test-key")


def test_download_timeout(
    api,
    client,
    monkeypatch,
):
    """Stop polling after the configured timeout."""

    client.get_json.return_value = {"status": "RUNNING"}

    monkeypatch.setattr(
        "best_bird_pipeline.extract.gbif_batch.time.monotonic",
        Mock(side_effect=[0, 0, 11, 11]),
    )

    with pytest.raises(GBIFBatchTimeoutError):
        api.wait_for_download("test-key")


def test_read_archive(api, tmp_path):
    """Read tab-separated occurrence data."""

    archive_path = tmp_path / "test.zip"

    with ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "occurrences.csv",
            "gbifID\tscientificName\n1001\tGrus grus\n1002\tParus major\n",
        )

    result = api.read_archive(archive_path)

    assert len(result) == 2

    assert result["gbifID"].tolist() == [
        "1001",
        "1002",
    ]


def test_empty_archive_data(api, tmp_path):
    """Support CSV files without observations."""

    archive_path = tmp_path / "empty.zip"

    with ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "occurrences.csv",
            "gbifID\tscientificName\n",
        )

    result = api.read_archive(archive_path)

    assert result.empty
    assert "gbifID" in result.columns


def test_missing_csv(api, tmp_path):
    """Reject archives without CSV files."""

    archive_path = tmp_path / "invalid.zip"

    with ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "README.txt",
            "Not an occurrence file",
        )

    with pytest.raises(GBIFBatchDownloadError):
        api.read_archive(archive_path)


def test_fetch_download(api, client):
    """Retrieve and validate an existing download."""

    client.get_json.return_value = {
        "status": "SUCCEEDED",
        "downloadLink": ("https://api.gbif.org/example.zip"),
        "totalRecords": 2,
    }

    def create_archive(url, destination):
        with ZipFile(destination, "w") as archive:
            archive.writestr(
                "occurrences.csv",
                "gbifID\tscientificName\n1001\tGrus grus\n1002\tParus major\n",
            )

        return destination

    client.download_file.side_effect = create_archive

    dataframe, metadata = api.fetch_download("test-key")

    assert len(dataframe) == 2
    assert metadata["totalRecords"] == 2

    assert isinstance(
        dataframe,
        pd.DataFrame,
    )


def test_record_count_mismatch(
    api,
    client,
    monkeypatch,
):
    """Reject incomplete downloads."""

    client.get_json.return_value = {
        "status": "SUCCEEDED",
        "downloadLink": ("https://api.gbif.org/example.zip"),
        "totalRecords": 10,
    }

    monkeypatch.setattr(
        api,
        "read_archive",
        lambda path: pd.DataFrame({"gbifID": ["1001"]}),
    )

    with pytest.raises(
        GBIFBatchDownloadError,
        match="Expected 10 records",
    ):
        api.fetch_download("test-key")
