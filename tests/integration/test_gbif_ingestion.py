"""Integration tests for the GBIF ingestion pipeline."""

from datetime import date
from unittest.mock import Mock

import boto3
import pandas as pd
import pyarrow as pa
import pytest
from moto import mock_aws

from best_bird_pipeline.extract.gbif_api import GBIFSearchAPI
from best_bird_pipeline.extract.gbif_schema import GBIF_SCHEMA
from best_bird_pipeline.pipelines.ingest_gbif import (
    GBIFIngestionPipeline,
)
from best_bird_pipeline.storage.s3 import S3Storage

pytestmark = pytest.mark.integration

BUCKET_NAME = "test-birdwatching-bucket"
REGION = "eu-central-1"

SCIENTIFIC_NAMES = ["Grus grus", "Parus major"]

TAXON_KEYS = {
    "Grus grus": 1001,
    "Parus major": 1002,
}


@pytest.fixture
def storage():
    """Provide an isolated simulated S3 bucket."""

    with mock_aws():
        client = boto3.client(
            "s3",
            region_name=REGION,
        )

        client.create_bucket(
            Bucket=BUCKET_NAME,
            CreateBucketConfiguration={
                "LocationConstraint": REGION,
            },
        )

        yield S3Storage(
            bucket_name=BUCKET_NAME,
            region_name=REGION,
            client=client,
        )


@pytest.fixture
def observations():
    """Provide observations across two months."""

    return pd.DataFrame(
        {
            "gbifID": ["1001", "1002", "1003", "1004"],
            "speciesKey": [1001, 1002, 1001, 1002],
            "species": [
                "Grus grus",
                "Parus major",
                "Grus grus",
                "Parus major",
            ],
            "year": [2025, 2025, 2025, 2025],
            "month": [6, 6, 6, 7],
            "day": [29, 29, 30, 2],
            "eventDate": [
                "2025-06-29",
                "2025-06-29",
                "2025-06-30",
                "2025-07-02",
            ],
            "decimalLatitude": [53.5, 52.5, 51.5, 54.0],
            "decimalLongitude": [10.0, 11.0, 12.0, 9.0],
            "individualCount": [5, None, 3, 2],
            "recordedBy": [
                "obsr2|obsr1",
                None,
                "obsr3",
                "obsr4",
            ],
            "issues": [
                ["ISSUE_A"],
                [],
                [],
                ["ISSUE_B"],
            ],
        }
    )


@pytest.fixture
def search_api(observations):
    """Simulate date-specific Search API responses."""

    api = Mock(spec=GBIFSearchAPI)

    api.resolve_taxon_keys.return_value = TAXON_KEYS

    def fetch_daily_observations(
        observation_date,
        taxon_keys,
    ):
        return observations.loc[
            observations["eventDate"] == observation_date.isoformat()
        ].copy()

    api.fetch_daily_observations.side_effect = fetch_daily_observations

    return api


@pytest.fixture
def batch_fetcher(observations):
    """Simulate date-specific Batch API responses."""

    def fetch_batch(
        start_date,
        end_date,
        taxon_keys,
    ):
        dataframe = observations.loc[
            observations["eventDate"].between(
                start_date.isoformat(),
                end_date.isoformat(),
            )
        ].copy()

        dataframe["issue"] = dataframe["issues"].map(lambda issues: ";".join(issues))

        dataframe = dataframe.drop(columns=["issues"])

        dataframe = dataframe.astype("string")

        download_key = f"test-{start_date.isoformat()}-{end_date.isoformat()}"

        return dataframe, download_key

    return Mock(side_effect=fetch_batch)


@pytest.fixture
def pipeline(
    search_api,
    batch_fetcher,
    storage,
):
    """Provide a complete ingestion pipeline."""

    return GBIFIngestionPipeline(
        search_api=search_api,
        batch_fetcher=batch_fetcher,
        storage=storage,
    )


def test_single_day_ingestion(pipeline, storage):
    """Ingest Search API data and preserve observation values."""

    observation_date = date(2025, 6, 29)

    result = pipeline.run(
        start_date=observation_date,
        end_date=observation_date,
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert result.processed_days == 1
    assert result.observations_written == 2
    assert result.empty_days == 0
    assert result.search_requests == 1

    data_key = pipeline.build_data_key(observation_date)
    metadata_key = pipeline.build_metadata_key(observation_date)

    assert storage.object_exists(data_key)
    assert storage.object_exists(metadata_key)

    dataframe = storage.read_parquet(data_key)
    metadata = storage.read_json(metadata_key)

    assert len(dataframe) == 2
    assert dataframe["gbifID"].tolist() == ["1001", "1002"]

    assert dataframe["observation_date"].eq(observation_date).all()

    assert dataframe["recordedBy"].iloc[0] == "obsr1;obsr2"

    assert dataframe["individualCount"].iloc[0] == 5
    assert pd.isna(dataframe["individualCount"].iloc[1])

    assert dataframe["issues"].iloc[0] == ["ISSUE_A"]

    assert dataframe["extraction_source"].eq("gbif_search").all()

    assert metadata["status"] == "success"
    assert metadata["observation_count"] == 2
    assert metadata["download_key"] is None


def test_cross_month_batch_ingestion(
    pipeline,
    storage,
    batch_fetcher,
):
    """Split batch data into correct daily and monthly partitions."""

    result = pipeline.run(
        start_date=date(2025, 6, 29),
        end_date=date(2025, 7, 2),
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert result.requested_days == 4
    assert result.processed_days == 4
    assert result.skipped_days == 0
    assert result.empty_days == 1
    assert result.observations_written == 4

    assert result.batch_requests == 2
    assert result.search_requests == 0

    assert batch_fetcher.call_count == 2

    batch_fetcher.assert_any_call(
        date(2025, 6, 29),
        date(2025, 6, 30),
        TAXON_KEYS,
    )

    batch_fetcher.assert_any_call(
        date(2025, 7, 1),
        date(2025, 7, 2),
        TAXON_KEYS,
    )

    expected_keys = {
        "raw/gbif/year=2025/month=06/2025-06-29.parquet",
        "raw/gbif/year=2025/month=06/2025-06-30.parquet",
        "raw/gbif/year=2025/month=07/2025-07-01.parquet",
        "raw/gbif/year=2025/month=07/2025-07-02.parquet",
    }

    assert set(result.written_keys) == expected_keys

    expected_ids = {
        date(2025, 6, 29): ["1001", "1002"],
        date(2025, 6, 30): ["1003"],
        date(2025, 7, 1): [],
        date(2025, 7, 2): ["1004"],
    }

    all_observations = []

    for observation_date, ids in expected_ids.items():
        data_key = pipeline.build_data_key(observation_date)
        metadata_key = pipeline.build_metadata_key(observation_date)

        dataframe = storage.read_parquet(data_key)
        metadata = storage.read_json(metadata_key)

        assert len(dataframe) == len(ids)
        assert sorted(dataframe["gbifID"].tolist()) == ids

        assert dataframe["observation_date"].eq(observation_date).all()

        assert list(dataframe.columns) == GBIF_SCHEMA.names

        assert metadata["status"] == "success"
        assert metadata["observation_count"] == len(ids)
        assert metadata["extraction_source"] == "gbif_batch"

        assert metadata["observation_date"] == (observation_date.isoformat())

        assert metadata["download_key"]

        all_observations.append(dataframe)

    combined = pd.concat(
        all_observations,
        ignore_index=True,
    )

    assert len(combined) == 4
    assert combined["gbifID"].is_unique

    assert set(combined["gbifID"]) == {"1001", "1002", "1003", "1004"}


def test_empty_partition_schema(pipeline, storage):
    """Preserve the expected schema for empty days."""

    observation_date = date(2025, 7, 1)

    result = pipeline.run(
        start_date=observation_date,
        end_date=observation_date,
        scientific_names=SCIENTIFIC_NAMES,
    )

    dataframe = storage.read_parquet(pipeline.build_data_key(observation_date))

    metadata = storage.read_json(pipeline.build_metadata_key(observation_date))

    assert result.empty_days == 1
    assert dataframe.empty

    actual_schema = pa.Table.from_pandas(
        dataframe,
        preserve_index=False,
    ).schema

    assert actual_schema.names == GBIF_SCHEMA.names
    assert actual_schema.types == GBIF_SCHEMA.types

    assert metadata["status"] == "success"
    assert metadata["observation_count"] == 0


def test_idempotent_ingestion(
    pipeline,
    storage,
    search_api,
    batch_fetcher,
):
    """Skip successfully ingested days during reruns."""

    start_date = date(2025, 6, 29)
    end_date = date(2025, 7, 2)

    first_result = pipeline.run(
        start_date=start_date,
        end_date=end_date,
        scientific_names=SCIENTIFIC_NAMES,
    )

    original_metadata = {
        key: storage.read_json(key)
        for key in [
            pipeline.build_metadata_key(date(2025, 6, 29)),
            pipeline.build_metadata_key(date(2025, 6, 30)),
            pipeline.build_metadata_key(date(2025, 7, 1)),
            pipeline.build_metadata_key(date(2025, 7, 2)),
        ]
    }

    search_api.reset_mock()
    batch_fetcher.reset_mock()

    second_result = pipeline.run(
        start_date=start_date,
        end_date=end_date,
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert first_result.processed_days == 4

    assert second_result.processed_days == 0
    assert second_result.skipped_days == 4
    assert second_result.observations_written == 0

    search_api.fetch_daily_observations.assert_not_called()
    batch_fetcher.assert_not_called()

    for key, metadata in original_metadata.items():
        assert storage.read_json(key) == metadata


def test_partial_ingestion_rerun(
    pipeline,
    storage,
    batch_fetcher,
):
    """Process only dates missing from a previous run."""

    pipeline.run(
        start_date=date(2025, 6, 29),
        end_date=date(2025, 6, 30),
        scientific_names=SCIENTIFIC_NAMES,
    )

    metadata_key = pipeline.build_metadata_key(date(2025, 6, 29))

    original_metadata = storage.read_json(metadata_key)

    batch_fetcher.reset_mock()

    result = pipeline.run(
        start_date=date(2025, 6, 29),
        end_date=date(2025, 7, 2),
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert result.requested_days == 4
    assert result.skipped_days == 2
    assert result.processed_days == 2
    assert result.observations_written == 1
    assert result.empty_days == 1

    batch_fetcher.assert_called_once_with(
        date(2025, 7, 1),
        date(2025, 7, 2),
        TAXON_KEYS,
    )

    assert storage.read_json(metadata_key) == original_metadata

    dataframe = storage.read_parquet(pipeline.build_data_key(date(2025, 7, 2)))

    assert dataframe["gbifID"].tolist() == ["1004"]


def test_overwrite_updates_observations(
    pipeline,
    storage,
    observations,
):
    """Replace existing observations during an overwrite."""

    observation_date = date(2025, 6, 29)

    pipeline.run(
        start_date=observation_date,
        end_date=observation_date,
        scientific_names=SCIENTIFIC_NAMES,
    )

    observations.loc[
        observations["gbifID"] == "1001",
        "individualCount",
    ] = 10

    result = pipeline.run(
        start_date=observation_date,
        end_date=observation_date,
        scientific_names=SCIENTIFIC_NAMES,
        overwrite=True,
    )

    dataframe = storage.read_parquet(pipeline.build_data_key(observation_date))

    assert result.processed_days == 1
    assert result.skipped_days == 0

    assert len(dataframe) == 2
    assert dataframe["gbifID"].is_unique

    updated_count = dataframe.loc[
        dataframe["gbifID"] == "1001",
        "individualCount",
    ].iloc[0]

    assert updated_count == 10


def test_recovery_after_failed_upload(
    pipeline,
    storage,
    monkeypatch,
):
    """Recover an incomplete ingestion during a rerun."""

    observation_date = date(2025, 6, 29)

    data_key = pipeline.build_data_key(observation_date)
    metadata_key = pipeline.build_metadata_key(observation_date)

    with monkeypatch.context() as patch:
        patch.setattr(
            storage,
            "write_parquet",
            Mock(side_effect=RuntimeError("Upload failed")),
        )

        with pytest.raises(
            RuntimeError,
            match="Upload failed",
        ):
            pipeline.run(
                start_date=observation_date,
                end_date=observation_date,
                scientific_names=SCIENTIFIC_NAMES,
            )

    metadata = storage.read_json(metadata_key)

    assert metadata["status"] == "in_progress"
    assert not storage.object_exists(data_key)

    # Retry using the original S3Storage implementation.
    result = pipeline.run(
        start_date=observation_date,
        end_date=observation_date,
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert result.processed_days == 1
    assert result.observations_written == 2

    dataframe = storage.read_parquet(data_key)
    metadata = storage.read_json(metadata_key)

    assert len(dataframe) == 2
    assert metadata["status"] == "success"
    assert metadata["observation_count"] == 2


def test_missing_metadata_requires_reload(
    pipeline,
    storage,
    search_api,
):
    """Reload a partition without completion metadata."""

    observation_date = date(2025, 6, 29)

    pipeline.run(
        start_date=observation_date,
        end_date=observation_date,
        scientific_names=SCIENTIFIC_NAMES,
    )

    metadata_key = pipeline.build_metadata_key(observation_date)

    data_key = pipeline.build_data_key(observation_date)

    client = boto3.client(
        "s3",
        region_name=REGION,
    )

    client.delete_object(
        Bucket=BUCKET_NAME,
        Key=metadata_key,
    )

    assert storage.object_exists(data_key)
    assert not storage.object_exists(metadata_key)

    search_api.reset_mock()

    result = pipeline.run(
        start_date=observation_date,
        end_date=observation_date,
        scientific_names=SCIENTIFIC_NAMES,
    )

    assert result.processed_days == 1
    assert result.skipped_days == 0

    search_api.fetch_daily_observations.assert_called_once()

    metadata = storage.read_json(metadata_key)

    assert metadata["status"] == "success"
    assert metadata["observation_count"] == 2
