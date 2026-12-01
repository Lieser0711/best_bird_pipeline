"""Integration tests for the GBIF availability monitoring pipeline."""

from datetime import UTC, date, datetime
from io import BytesIO
from json import dumps as json_dumps
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

import boto3
import pandas as pd
import pyarrow.parquet as pq
import pytest
import requests
import responses
from moto import mock_aws

from best_bird_pipeline.extract.availability_schema import (
    AVAILABILITY_COUNTS_SCHEMA,
    AVAILABILITY_PERIODS_SCHEMA,
)
from best_bird_pipeline.extract.gbif_api import GBIFSearchAPI
from best_bird_pipeline.extract.gbif_availability import (
    GBIFAvailabilityAPI,
)
from best_bird_pipeline.extract.gbif_client import GBIFClient
from best_bird_pipeline.pipelines import monitor_availability
from best_bird_pipeline.pipelines.monitor_availability import (
    GBIFAvailabilityPipeline,
    MonitoringSnapshot,
)
from best_bird_pipeline.storage.s3 import S3Storage

pytestmark = pytest.mark.integration


BUCKET_NAME = "bird-monitoring-integration-test"
AWS_REGION = "eu-central-1"

GBIF_BASE_URL = "https://api.gbif.org/v1"

SNAPSHOT_DATE = date(2026, 12, 1)

SCIENTIFIC_NAMES = [
    "Turdus merula",
    "Parus major",
]

TAXON_KEYS = {
    "Turdus merula": 2490719,
    "Parus major": 2492326,
}


@pytest.fixture(autouse=True)
def freeze_monitoring_time(monkeypatch):
    """Use a deterministic monitoring timestamp."""

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            fixed_time = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)

            if tz is None:
                return fixed_time.replace(tzinfo=None)

            return fixed_time.astimezone(tz)

    monkeypatch.setattr(
        monitor_availability,
        "datetime",
        FrozenDateTime,
    )


@pytest.fixture
def storage():
    """Create an isolated Moto S3 bucket."""

    with mock_aws():
        client = boto3.client(
            "s3",
            region_name=AWS_REGION,
        )

        client.create_bucket(
            Bucket=BUCKET_NAME,
            CreateBucketConfiguration={
                "LocationConstraint": AWS_REGION,
            },
        )

        yield S3Storage(
            bucket_name=BUCKET_NAME,
            region_name=AWS_REGION,
            client=client,
        )


def species_match_callback(request):
    """Return a simulated GBIF species match."""

    query = parse_qs(urlparse(request.url).query)

    scientific_name = query["name"][0]

    taxon_key = TAXON_KEYS[scientific_name]

    payload = {
        "usageKey": taxon_key,
        "scientificName": scientific_name,
        "rank": "SPECIES",
        "matchType": "EXACT",
        "confidence": 100,
        "status": "ACCEPTED",
    }

    return (
        200,
        {"Content-Type": "application/json"},
        json_dumps(payload),
    )


@pytest.fixture
def availability_data():
    """Simulated GBIF occurrence counts by observation date."""

    return {
        "2026-11-28": {
            "dataset-a": 100,
            "dataset-b": 50,
        },
        "2026-11-29": {
            "dataset-a": 200,
        },
        "2026-11-30": {},
    }


def build_availability_response(dataset_counts):
    """Build a simulated GBIF facet response."""

    return {
        "count": sum(dataset_counts.values()),
        "results": [],
        "endOfRecords": True,
        "facets": [
            {
                "field": "DATASET_KEY",
                "counts": [
                    {
                        "name": dataset_key,
                        "count": count,
                    }
                    for dataset_key, count in dataset_counts.items()
                ],
            }
        ],
    }


@pytest.fixture
def gbif_http(availability_data):
    """Mock GBIF HTTP endpoints."""

    def availability_callback(request):
        query = parse_qs(urlparse(request.url).query)

        event_date = query["eventDate"][0]

        assert query["country"] == ["DE"]
        assert query["hasCoordinate"] == ["true"]
        assert query["hasGeospatialIssue"] == ["false"]
        assert query["occurrenceStatus"] == ["PRESENT"]
        assert query["facet"] == ["datasetKey"]
        assert query["limit"] == ["0"]

        assert set(query["taxonKey"]) == {str(key) for key in TAXON_KEYS.values()}

        dataset_counts = availability_data[event_date]

        payload = build_availability_response(dataset_counts)

        return (
            200,
            {"Content-Type": "application/json"},
            json_dumps(payload),
        )

    with responses.RequestsMock(assert_all_requests_are_fired=False) as http_mock:
        http_mock.add_callback(
            responses.GET,
            f"{GBIF_BASE_URL}/species/match",
            callback=species_match_callback,
        )

        http_mock.add_callback(
            responses.GET,
            f"{GBIF_BASE_URL}/occurrence/search",
            callback=availability_callback,
        )

        yield http_mock


@pytest.fixture
def pipeline(storage, gbif_http):
    """Create the actual monitoring pipeline."""

    settings = Mock(
        gbif_base_url=GBIF_BASE_URL,
        http_timeout_seconds=10,
        http_max_retries=1,
        gbif_username=None,
        gbif_password=None,
    )

    with GBIFClient(settings) as client:
        search_api = GBIFSearchAPI(client)

        availability_api = GBIFAvailabilityAPI(client)

        yield GBIFAvailabilityPipeline(
            search_api=search_api,
            availability_api=availability_api,
            storage=storage,
            monitoring_prefix="monitoring",
        )


def run_daily(
    pipeline,
    lookback_days=3,
    overwrite=False,
):
    """Execute a daily monitoring run."""

    return pipeline.run(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        snapshot_date=SNAPSHOT_DATE,
        lookback_days=lookback_days,
        overwrite=overwrite,
    )


def count_availability_requests(http_mock):
    """Count HTTP requests to the occurrence search API."""

    return sum(
        urlparse(http_call.request.url).path == "/v1/occurrence/search"
        for http_call in http_mock.calls
    )


def test_daily_monitoring_end_to_end(
    pipeline,
    storage,
    gbif_http,
):
    result = run_daily(pipeline)

    assert result.skipped is False
    assert result.snapshot_date == SNAPSHOT_DATE
    assert result.granularity == "daily"

    assert result.planned_periods == 3
    assert result.collected_periods == 3
    assert result.dataset_rows == 3
    assert result.unique_datasets == 2
    assert result.total_observations == 350
    assert result.empty_periods == 1

    assert storage.object_exists(result.counts_key)
    assert storage.object_exists(result.periods_key)
    assert storage.object_exists(result.metadata_key)

    assert count_availability_requests(gbif_http) == 3


def test_monitoring_parquet_roundtrip(
    pipeline,
    storage,
):
    result = run_daily(pipeline)

    counts = storage.read_parquet(result.counts_key)

    periods = storage.read_parquet(result.periods_key)

    assert counts.columns.tolist() == (AVAILABILITY_COUNTS_SCHEMA.names)

    assert periods.columns.tolist() == (AVAILABILITY_PERIODS_SCHEMA.names)

    assert len(counts) == 3
    assert len(periods) == 3

    assert counts["observation_count"].sum() == 350

    assert periods["total_observation_count"].sum() == 350

    assert counts["snapshot_date"].eq(SNAPSHOT_DATE).all()

    assert periods["snapshot_date"].eq(SNAPSHOT_DATE).all()

    assert counts["config_hash"].eq(result.config_hash).all()

    assert periods["config_hash"].eq(result.config_hash).all()

    plan = pipeline.create_plan(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        snapshot_date=SNAPSHOT_DATE,
        lookback_days=3,
    )

    stored_snapshot = MonitoringSnapshot(
        plan=plan,
        counts=counts,
        periods=periods,
    )

    pipeline.validate_snapshot(stored_snapshot)


def test_stored_parquet_schema(
    pipeline,
    storage,
):
    result = run_daily(pipeline)

    counts_schema = pq.read_schema(BytesIO(storage.read_bytes(result.counts_key)))

    periods_schema = pq.read_schema(BytesIO(storage.read_bytes(result.periods_key)))

    assert counts_schema.equals(
        AVAILABILITY_COUNTS_SCHEMA,
        check_metadata=False,
    )

    assert periods_schema.equals(
        AVAILABILITY_PERIODS_SCHEMA,
        check_metadata=False,
    )


def test_monitoring_metadata(
    pipeline,
    storage,
):
    result = run_daily(pipeline)

    metadata = storage.read_json(result.metadata_key)

    assert metadata["status"] == "success"
    assert metadata["snapshot_date"] == "2026-12-01"
    assert metadata["granularity"] == "daily"

    assert metadata["period_start"] == "2026-11-28"
    assert metadata["period_end"] == "2026-11-30"

    assert metadata["planned_periods"] == 3
    assert metadata["collected_periods"] == 3

    assert metadata["dataset_rows"] == 3
    assert metadata["unique_datasets"] == 2
    assert metadata["total_observations"] == 350
    assert metadata["empty_periods"] == 1

    assert metadata["config_hash"] == result.config_hash

    assert metadata["counts_key"] == result.counts_key
    assert metadata["periods_key"] == result.periods_key

    assert "started_at" in metadata
    assert "completed_at" in metadata
    assert "failed_at" not in metadata


def test_empty_monitoring_snapshot(
    pipeline,
    storage,
    availability_data,
):
    for observation_date in availability_data:
        availability_data[observation_date] = {}

    result = run_daily(pipeline)

    assert result.total_observations == 0
    assert result.dataset_rows == 0
    assert result.unique_datasets == 0
    assert result.empty_periods == 3
    assert result.collected_periods == 3

    counts = storage.read_parquet(result.counts_key)

    periods = storage.read_parquet(result.periods_key)

    assert counts.empty
    assert len(periods) == 3

    assert periods["total_observation_count"].eq(0).all()
    assert periods["dataset_count"].eq(0).all()

    metadata = storage.read_json(result.metadata_key)

    assert metadata["status"] == "success"


def test_monthly_monitoring_end_to_end(
    pipeline,
    storage,
    availability_data,
    gbif_http,
):
    availability_data.update(
        {
            "2026-10-01,2026-10-31": {
                "dataset-a": 1000,
                "dataset-b": 500,
            },
            "2026-11-01,2026-11-30": {
                "dataset-a": 800,
            },
        }
    )

    result = pipeline.run(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="monthly",
        snapshot_date=SNAPSHOT_DATE,
        history_start=date(2026, 10, 1),
    )

    assert result.granularity == "monthly"
    assert result.planned_periods == 2
    assert result.collected_periods == 2
    assert result.total_observations == 2300
    assert result.unique_datasets == 2

    assert "/availability/monthly/" in result.counts_key

    periods = storage.read_parquet(result.periods_key)

    assert periods["granularity"].eq("monthly").all()

    assert periods["period_start"].tolist() == [
        date(2026, 10, 1),
        date(2026, 11, 1),
    ]

    assert periods["period_end"].tolist() == [
        date(2026, 10, 31),
        date(2026, 11, 30),
    ]

    assert count_availability_requests(gbif_http) == 2


def test_monitoring_is_idempotent(
    pipeline,
    storage,
    gbif_http,
):
    first_result = run_daily(pipeline)

    first_counts = storage.read_bytes(first_result.counts_key)

    first_periods = storage.read_bytes(first_result.periods_key)

    first_metadata = storage.read_bytes(first_result.metadata_key)

    initial_request_count = count_availability_requests(gbif_http)

    second_result = run_daily(pipeline)

    assert first_result.skipped is False
    assert second_result.skipped is True

    assert first_result.config_hash == second_result.config_hash

    assert count_availability_requests(gbif_http) == initial_request_count

    assert storage.read_bytes(second_result.counts_key) == first_counts

    assert storage.read_bytes(second_result.periods_key) == first_periods

    assert storage.read_bytes(second_result.metadata_key) == first_metadata

    assert len(storage.list_objects("monitoring/")) == 3


def test_monitoring_overwrite(
    pipeline,
    storage,
    availability_data,
    gbif_http,
):
    first_result = run_daily(pipeline)

    assert first_result.total_observations == 350

    availability_data["2026-11-28"]["dataset-a"] = 150

    availability_data["2026-11-30"] = {
        "dataset-b": 80,
    }

    second_result = run_daily(
        pipeline,
        overwrite=True,
    )

    assert second_result.skipped is False

    assert second_result.total_observations == 480
    assert second_result.empty_periods == 0

    assert first_result.counts_key == second_result.counts_key

    assert first_result.config_hash == second_result.config_hash

    counts = storage.read_parquet(second_result.counts_key)

    assert counts["observation_count"].sum() == 480

    metadata = storage.read_json(second_result.metadata_key)

    assert metadata["total_observations"] == 480
    assert metadata["status"] == "success"

    assert count_availability_requests(gbif_http) == 6

    assert len(storage.list_objects("monitoring/")) == 3


def test_changed_configuration_creates_new_snapshot(
    pipeline,
    storage,
):
    first_result = run_daily(
        pipeline,
        lookback_days=3,
    )

    second_result = run_daily(
        pipeline,
        lookback_days=2,
    )

    assert second_result.skipped is False

    assert first_result.config_hash != second_result.config_hash

    assert first_result.counts_key != second_result.counts_key

    assert storage.object_exists(first_result.counts_key)

    assert storage.object_exists(second_result.counts_key)

    assert second_result.collected_periods == 2
    assert second_result.total_observations == 200

    assert len(storage.list_objects("monitoring/")) == 6


def simulate_api_failure(http_mock):
    """Replace the availability endpoint with an error."""

    http_mock.replace(
        responses.GET,
        f"{GBIF_BASE_URL}/occurrence/search",
        json={"error": "Simulated API failure"},
        status=400,
    )


def test_monitoring_api_failure(
    pipeline,
    storage,
    gbif_http,
):
    plan = pipeline.create_plan(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        snapshot_date=SNAPSHOT_DATE,
        lookback_days=3,
    )

    keys = pipeline.build_snapshot_keys(plan)

    simulate_api_failure(gbif_http)

    with pytest.raises(requests.HTTPError):
        run_daily(pipeline)

    assert storage.object_exists(keys.metadata)

    assert not storage.object_exists(keys.counts)
    assert not storage.object_exists(keys.periods)

    metadata = storage.read_json(keys.metadata)

    assert metadata["status"] == "failed"
    assert metadata["error_type"] == "HTTPError"
    assert "failed_at" in metadata

    assert not pipeline.is_snapshot_complete(plan)


def test_monitoring_recovers_after_api_failure(
    pipeline,
    storage,
    gbif_http,
):
    simulate_api_failure(gbif_http)

    with pytest.raises(requests.HTTPError):
        run_daily(pipeline)

    gbif_http.replace(
        responses.GET,
        f"{GBIF_BASE_URL}/occurrence/search",
        json=build_availability_response({"dataset-a": 100}),
        status=200,
    )

    result = run_daily(pipeline)

    assert result.skipped is False
    assert result.collected_periods == 3
    assert result.total_observations == 300

    assert storage.object_exists(result.counts_key)
    assert storage.object_exists(result.periods_key)

    metadata = storage.read_json(result.metadata_key)

    assert metadata["status"] == "success"
    assert "failed_at" not in metadata
    assert "completed_at" in metadata


@pytest.mark.parametrize(
    "missing_file",
    ["counts_key", "periods_key"],
)
def test_monitoring_recovers_missing_file(
    pipeline,
    storage,
    missing_file,
):
    first_result = run_daily(pipeline)

    missing_key = getattr(
        first_result,
        missing_file,
    )

    client = boto3.client(
        "s3",
        region_name=AWS_REGION,
    )

    client.delete_object(
        Bucket=BUCKET_NAME,
        Key=missing_key,
    )

    assert not storage.object_exists(missing_key)

    second_result = run_daily(pipeline)

    assert second_result.skipped is False
    assert second_result.total_observations == 350

    assert storage.object_exists(second_result.counts_key)

    assert storage.object_exists(second_result.periods_key)

    metadata = storage.read_json(second_result.metadata_key)

    assert metadata["status"] == "success"


def test_monitoring_preserves_snapshot_history(
    pipeline,
    storage,
    availability_data,
    monkeypatch,
):
    first_result = run_daily(pipeline)

    first_counts = storage.read_parquet(first_result.counts_key)

    class NextDayDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            fixed_time = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)

            if tz is None:
                return fixed_time.replace(tzinfo=None)

            return fixed_time.astimezone(tz)

    monkeypatch.setattr(
        monitor_availability,
        "datetime",
        NextDayDateTime,
    )

    availability_data["2026-11-29"]["dataset-a"] = 250

    availability_data["2026-11-30"] = {
        "dataset-b": 80,
    }

    availability_data["2026-12-01"] = {
        "dataset-a": 120,
    }

    second_result = pipeline.run(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        snapshot_date=date(2026, 12, 2),
        lookback_days=3,
    )

    assert second_result.skipped is False

    assert first_result.config_hash == second_result.config_hash

    assert first_result.counts_key != second_result.counts_key

    assert second_result.total_observations == 450

    stored_first_counts = storage.read_parquet(first_result.counts_key)

    pd.testing.assert_frame_equal(
        first_counts,
        stored_first_counts,
    )

    assert len(storage.list_objects("monitoring/")) == 6
