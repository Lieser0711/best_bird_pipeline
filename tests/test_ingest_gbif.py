"""Unit tests for orchestrate GBIF occurence ingestion into S3."""

from datetime import date
from unittest.mock import Mock

import pytest

from best_bird_pipeline.extract.gbif_api import (
    GBIFSearchAPI,
    GBIFSearchLimitError,
)
from best_bird_pipeline.extract.gbif_schema import (
    create_empty_dataframe,
)
from best_bird_pipeline.pipelines.ingest_gbif import (
    GBIFIngestionPipeline,
)
from best_bird_pipeline.storage.s3 import S3Storage

TEST_DATE = date(2025, 6, 15)

SCIENTIFIC_NAMES = ["Grus grus"]

TAXON_KEYS = {"Grus grus": 1001}


@pytest.fixture
def search_api():

    api = Mock(spec=GBIFSearchAPI)

    api.resolve_taxon_keys.return_value = TAXON_KEYS

    api.fetch_daily_observations.return_value = create_empty_dataframe()

    return api


@pytest.fixture
def batch_fetcher():

    return Mock(
        return_value=(
            create_empty_dataframe(),
            "test-download-key",
        )
    )


@pytest.fixture
def storage():

    storage = Mock(spec=S3Storage)

    storage.object_exists.return_value = False

    return storage


@pytest.fixture
def pipeline(
    search_api,
    batch_fetcher,
    storage,
):

    return GBIFIngestionPipeline(
        search_api=search_api,
        batch_fetcher=batch_fetcher,
        storage=storage,
    )


def test_build_data_key(pipeline):

    result = pipeline.build_data_key(TEST_DATE)

    assert result == ("raw/gbif/year=2025/month=06/2025-06-15.parquet")


def test_build_metadata_key(pipeline):

    result = pipeline.build_metadata_key(TEST_DATE)

    assert result == ("raw/metadata/gbif/year=2025/month=06/2025-06-15.json")


def test_single_day_uses_search(
    pipeline,
    search_api,
    batch_fetcher,
):

    result = pipeline.run(
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        scientific_names=SCIENTIFIC_NAMES,
    )

    search_api.fetch_daily_observations.assert_called_once()

    batch_fetcher.assert_not_called()

    assert result.processed_days == 1
    assert result.search_requests == 1
    assert result.batch_requests == 0


def test_multiple_days_use_batch(
    pipeline,
    search_api,
    batch_fetcher,
):

    result = pipeline.run(
        start_date=date(2025, 6, 1),
        end_date=date(2025, 6, 3),
        scientific_names=SCIENTIFIC_NAMES,
    )

    batch_fetcher.assert_called_once_with(
        date(2025, 6, 1),
        date(2025, 6, 3),
        TAXON_KEYS,
    )

    search_api.fetch_daily_observations.assert_not_called()

    assert result.processed_days == 3
    assert result.batch_requests == 1


def test_existing_day_is_skipped(
    pipeline,
    storage,
    search_api,
    batch_fetcher,
):

    config_hash = pipeline.build_config_hash(TAXON_KEYS)

    storage.object_exists.return_value = True

    storage.read_json.return_value = {
        "status": "success",
        "config_hash": config_hash,
        "observation_date": TEST_DATE.isoformat(),
    }

    result = pipeline.run(
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert result.skipped_days == 1
    assert result.processed_days == 0

    search_api.fetch_daily_observations.assert_not_called()

    batch_fetcher.assert_not_called()

    storage.write_parquet.assert_not_called()


def test_overwrite_existing_day(
    pipeline,
    storage,
    search_api,
):

    storage.object_exists.return_value = True

    result = pipeline.run(
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        scientific_names=SCIENTIFIC_NAMES,
        overwrite=True,
    )

    assert result.processed_days == 1
    assert result.skipped_days == 0

    search_api.fetch_daily_observations.assert_called_once()

    storage.object_exists.assert_not_called()


def test_empty_day_is_written(
    pipeline,
    storage,
):

    result = pipeline.run(
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert result.empty_days == 1
    assert result.observations_written == 0

    storage.write_parquet.assert_called_once()

    assert storage.write_json.call_count == 2

    metadata = storage.write_json.call_args.kwargs["data"]

    assert metadata["status"] == "success"
    assert metadata["observation_count"] == 0


def test_changed_configuration_requires_reload(
    pipeline,
    storage,
):

    storage.object_exists.return_value = True

    storage.read_json.return_value = {
        "status": "success",
        "config_hash": "old-configuration",
        "observation_date": TEST_DATE.isoformat(),
    }

    result = pipeline.run(
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert result.processed_days == 1
    assert result.skipped_days == 0


def test_search_limit_fallback(
    pipeline,
    search_api,
    batch_fetcher,
):

    search_api.fetch_daily_observations.side_effect = GBIFSearchLimitError(
        "Search limit exceeded"
    )

    result = pipeline.run(
        start_date=TEST_DATE,
        end_date=TEST_DATE,
        scientific_names=SCIENTIFIC_NAMES,
    )

    batch_fetcher.assert_called_once_with(
        TEST_DATE,
        TEST_DATE,
        TAXON_KEYS,
    )

    assert result.search_requests == 1
    assert result.batch_requests == 1
    assert result.processed_days == 1


def test_failed_parquet_upload(
    pipeline,
    storage,
):

    storage.write_parquet.side_effect = RuntimeError("Upload failed")

    with pytest.raises(
        RuntimeError,
        match="Upload failed",
    ):
        pipeline.run(
            start_date=TEST_DATE,
            end_date=TEST_DATE,
            scientific_names=SCIENTIFIC_NAMES,
        )

    assert storage.write_json.call_count == 1

    metadata = storage.write_json.call_args.kwargs["data"]

    assert metadata["status"] == "in_progress"
