from datetime import UTC, date, datetime
from unittest.mock import Mock

import boto3
import pandas as pd
import pytest
from moto import mock_aws

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.open_meteo_api import (
    OpenMeteoAPI,
    WeatherLocation,
)
from best_bird_pipeline.pipelines.ingest_weather import (
    WeatherIngestionPipeline,
)
from best_bird_pipeline.storage.duckdb import (
    DuckDBStorage,
)
from best_bird_pipeline.storage.s3 import S3Storage

START_DATE = date(2025, 6, 1)
END_DATE = date(2025, 6, 30)

BUCKET_NAME = "weather-test-bucket"


@pytest.fixture
def settings():

    return Settings(
        s3_bucket_name=BUCKET_NAME,
        aws_region="eu-central-1",
        open_meteo_model="era5",
        open_meteo_timezone="Europe/Berlin",
        open_meteo_batch_size=2,
        open_meteo_request_interval_seconds=0,
    )


@pytest.fixture
def storage():

    with mock_aws():
        client = boto3.client(
            "s3",
            region_name="eu-central-1",
        )

        client.create_bucket(
            Bucket=BUCKET_NAME,
            CreateBucketConfiguration={
                "LocationConstraint": "eu-central-1",
            },
        )

        yield S3Storage(
            bucket_name=BUCKET_NAME,
            region_name="eu-central-1",
            client=client,
        )


@pytest.fixture
def grid_provider():

    provider = Mock(spec=DuckDBStorage)

    provider.get_weather_target_grids.return_value = pd.DataFrame(
        {
            "grid_id": [
                "Grid_A",
                "Grid_B",
                "Grid_C",
            ],
            "centroid_latitude": [
                53.55,
                52.52,
                48.13,
            ],
            "centroid_longitude": [
                10.0,
                13.4,
                11.58,
            ],
        }
    )

    return provider


def make_weather_data(
    locations,
    start_date,
    end_date,
):

    records = []

    for location in locations:
        for weather_date in pd.date_range(
            start_date,
            end_date,
        ).date:
            records.append(
                {
                    "grid_id": location.grid_id,
                    "weather_date": weather_date,
                    "requested_latitude": location.latitude,
                    "requested_longitude": location.longitude,
                    "latitude": location.latitude,
                    "longitude": location.longitude,
                    "elevation": 15.0,
                    "temperature_2m_mean": 18.5,
                    "precipitation_sum": 2.0,
                    "wind_speed_10m_max": 15.0,
                    "weather_model": "era5",
                    "timezone": "Europe/Berlin",
                    "extraction_source": "open_meteo_archive",
                    "extracted_at": datetime.now(UTC),
                }
            )

    return pd.DataFrame(records)


@pytest.fixture
def weather_api():

    api = Mock(spec=OpenMeteoAPI)

    api.fetch_daily_weather.side_effect = make_weather_data

    return api


@pytest.fixture
def pipeline(
    weather_api,
    grid_provider,
    storage,
    settings,
):

    return WeatherIngestionPipeline(
        weather_api=weather_api,
        grid_provider=grid_provider,
        storage=storage,
        settings=settings,
        raw_prefix="raw",
    )


@pytest.fixture
def location():

    return WeatherLocation(
        grid_id="Grid_A",
        latitude=53.55,
        longitude=10.0,
    )


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [
        (
            date(2025, 6, 30),
            date(2025, 6, 1),
        ),
        (
            date(2025, 6, 15),
            date(2025, 6, 30),
        ),
        (
            date(2025, 6, 1),
            date(2025, 6, 15),
        ),
    ],
)
def test_invalid_date_range(
    pipeline,
    start_date,
    end_date,
):

    with pytest.raises(ValueError):
        pipeline.run(
            start_date,
            end_date,
        )


def test_build_data_key(
    pipeline,
    location,
):

    key = pipeline.build_data_key(
        location,
        START_DATE,
    )

    assert key == ("raw/weather/year=2025/month=06/Grid_A.parquet")


def test_build_metadata_key(
    pipeline,
    location,
):

    key = pipeline.build_metadata_key(
        location,
        START_DATE,
    )

    assert key == ("raw/metadata/weather/year=2025/month=06/Grid_A.json")


def test_config_hash_is_deterministic(
    pipeline,
    location,
):

    assert pipeline.build_config_hash(location) == pipeline.build_config_hash(location)


def test_config_hash_changes_with_coordinates(
    pipeline,
    location,
):

    changed_location = WeatherLocation(
        grid_id=location.grid_id,
        latitude=54.0,
        longitude=location.longitude,
    )

    assert pipeline.build_config_hash(location) != pipeline.build_config_hash(
        changed_location
    )


def test_successful_ingestion(
    pipeline,
    storage,
    weather_api,
):

    result = pipeline.run(
        START_DATE,
        END_DATE,
    )

    assert result.requested_months == 1

    assert result.requested_grid_months == 3

    assert result.processed_grid_months == 3

    assert result.skipped_grid_months == 0

    assert result.weather_rows_written == 90

    assert result.batch_requests == 2

    assert len(result.written_keys) == 3

    assert weather_api.fetch_daily_weather.call_count == 2

    for key in result.written_keys:
        dataframe = storage.read_parquet(key)

        assert len(dataframe) == 30

        assert dataframe["grid_id"].nunique() == 1

        assert dataframe["weather_date"].nunique() == 30


def test_success_metadata(
    pipeline,
    storage,
    location,
):

    pipeline.run(
        START_DATE,
        END_DATE,
    )

    key = pipeline.build_metadata_key(
        location,
        START_DATE,
    )

    metadata = storage.read_json(key)

    assert metadata["status"] == "success"

    assert metadata["weather_row_count"] == 30

    assert metadata["weather_model"] == "era5"

    assert metadata["missing_values"] == {
        "temperature_2m_mean": 0,
        "precipitation_sum": 0,
        "wind_speed_10m_max": 0,
    }

    assert pipeline.is_grid_month_complete(
        location,
        START_DATE,
        END_DATE,
    )


def test_rerun_skips_existing_data(
    pipeline,
    storage,
    weather_api,
):

    first_result = pipeline.run(
        START_DATE,
        END_DATE,
    )

    original_keys = storage.list_objects(prefix="raw/weather/")

    weather_api.reset_mock()

    second_result = pipeline.run(
        START_DATE,
        END_DATE,
    )

    assert first_result.processed_grid_months == 3

    assert second_result.processed_grid_months == 0

    assert second_result.skipped_grid_months == 3

    assert second_result.weather_rows_written == 0

    assert second_result.batch_requests == 0

    weather_api.fetch_daily_weather.assert_not_called()

    assert sorted(original_keys) == sorted(storage.list_objects(prefix="raw/weather/"))


def test_overwrite_reprocesses_data(
    pipeline,
    storage,
    weather_api,
):

    first_result = pipeline.run(
        START_DATE,
        END_DATE,
    )

    weather_api.reset_mock()

    second_result = pipeline.run(
        START_DATE,
        END_DATE,
        overwrite=True,
    )

    assert second_result.processed_grid_months == 3

    assert second_result.skipped_grid_months == 0

    assert second_result.weather_rows_written == 90

    assert second_result.batch_requests == 2

    assert sorted(first_result.written_keys) == sorted(second_result.written_keys)

    assert len(storage.list_objects(prefix="raw/weather/")) == 3


def test_resume_after_batch_failure(
    pipeline,
    storage,
    weather_api,
):

    def fail_second_batch(
        locations,
        start_date,
        end_date,
    ):

        if any(location.grid_id == "Grid_C" for location in locations):
            raise RuntimeError("Simulated API failure.")

        return make_weather_data(
            locations,
            start_date,
            end_date,
        )

    weather_api.fetch_daily_weather.side_effect = fail_second_batch

    with pytest.raises(
        RuntimeError,
        match="Simulated API failure",
    ):
        pipeline.run(
            START_DATE,
            END_DATE,
        )

    assert len(storage.list_objects(prefix="raw/weather/")) == 2

    weather_api.reset_mock()

    weather_api.fetch_daily_weather.side_effect = make_weather_data

    result = pipeline.run(
        START_DATE,
        END_DATE,
    )

    assert result.processed_grid_months == 1

    assert result.skipped_grid_months == 2

    assert result.weather_rows_written == 30

    assert result.batch_requests == 1

    assert len(storage.list_objects(prefix="raw/weather/")) == 3


def test_failed_s3_write(
    pipeline,
    storage,
    location,
    monkeypatch,
):

    original_write = storage.write_parquet

    def fail_write(*args, **kwargs):

        raise RuntimeError("Simulated S3 failure.")

    monkeypatch.setattr(
        storage,
        "write_parquet",
        fail_write,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated S3 failure",
    ):
        pipeline.run(
            START_DATE,
            END_DATE,
        )

    metadata = storage.read_json(
        pipeline.build_metadata_key(
            location,
            START_DATE,
        )
    )

    assert metadata["status"] == "failed"

    assert not pipeline.is_grid_month_complete(
        location,
        START_DATE,
        END_DATE,
    )

    monkeypatch.setattr(
        storage,
        "write_parquet",
        original_write,
    )

    result = pipeline.run(
        START_DATE,
        END_DATE,
    )

    assert result.processed_grid_months == 3


def test_changed_coordinates_trigger_reload(
    pipeline,
    grid_provider,
):

    pipeline.run(
        START_DATE,
        END_DATE,
    )

    grids = grid_provider.get_weather_target_grids.return_value.copy()

    grids.loc[
        grids["grid_id"] == "Grid_A",
        "centroid_latitude",
    ] = 54.0

    grid_provider.get_weather_target_grids.return_value = grids

    result = pipeline.run(
        START_DATE,
        END_DATE,
    )

    assert result.processed_grid_months == 1

    assert result.skipped_grid_months == 2


def test_empty_month(
    pipeline,
    grid_provider,
    weather_api,
):

    grid_provider.get_weather_target_grids.return_value = pd.DataFrame(
        columns=[
            "grid_id",
            "centroid_latitude",
            "centroid_longitude",
        ]
    )

    result = pipeline.run(
        START_DATE,
        END_DATE,
    )

    assert result.requested_months == 1

    assert result.empty_months == 1

    assert result.processed_grid_months == 0

    assert result.weather_rows_written == 0

    weather_api.fetch_daily_weather.assert_not_called()


def test_multiple_months(
    pipeline,
    storage,
):

    result = pipeline.run(
        date(2025, 6, 1),
        date(2025, 7, 31),
    )

    assert result.requested_months == 2

    assert result.requested_grid_months == 6

    assert result.processed_grid_months == 6

    assert result.weather_rows_written == 183

    assert result.batch_requests == 4

    assert len(storage.list_objects(prefix="raw/weather/")) == 6
