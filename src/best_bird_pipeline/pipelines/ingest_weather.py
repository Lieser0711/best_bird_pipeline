"""Orchestrate Open-Meteo weather ingestion into S3."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from itertools import batched
from typing import Protocol
from urllib.parse import quote

import pandas as pd

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.open_meteo_api import (
    WEATHER_VARIABLES,
    OpenMeteoAPI,
    WeatherLocation,
)
from best_bird_pipeline.extract.open_meteo_schema import (
    WEATHER_SCHEMA,
    normalize_weather,
)
from best_bird_pipeline.storage.s3 import S3Storage
from best_bird_pipeline.utils.dates import iter_month_ranges

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1


class WeatherGridProvider(Protocol):
    """Provide relevant grid cells for weather extraction."""

    def get_weather_target_grids(
        self,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame: ...


@dataclass
class WeatherIngestionResult:
    """Summary of a weather ingestion run."""

    requested_months: int = 0

    requested_grid_months: int = 0

    processed_grid_months: int = 0

    skipped_grid_months: int = 0

    empty_months: int = 0

    weather_rows_written: int = 0

    batch_requests: int = 0

    written_keys: list[str] = field(default_factory=list)


class WeatherIngestionPipeline:
    """Ingest historical daily weather into S3."""

    def __init__(
        self,
        weather_api: OpenMeteoAPI,
        grid_provider: WeatherGridProvider,
        storage: S3Storage,
        settings: Settings,
        raw_prefix: str = "raw",
    ) -> None:

        self.weather_api = weather_api

        self.grid_provider = grid_provider

        self.storage = storage

        self.raw_prefix = raw_prefix.strip("/")

        self.batch_size = settings.open_meteo_batch_size

        self.request_interval_seconds = settings.open_meteo_request_interval_seconds

        self.model = settings.open_meteo_model

        self.timezone = settings.open_meteo_timezone

        if not self.raw_prefix.strip():
            raise ValueError("Raw prefix must not be empty.")

    @staticmethod
    def validate_date_range(
        start_date: date,
        end_date: date,
    ) -> None:
        """Require complete historical calendar months."""

        if start_date > end_date:
            raise ValueError("Start date must not exceed end date.")

        if start_date.day != 1:
            raise ValueError("Start date must be the first day of a month.")

        last_day = monthrange(
            end_date.year,
            end_date.month,
        )[1]

        if end_date.day != last_day:
            raise ValueError("End date must be the last day of a month.")

        if end_date >= datetime.now(UTC).date():
            raise ValueError("Only historical months are supported.")

    def load_locations(
        self,
        start_date: date,
        end_date: date,
    ) -> list[WeatherLocation]:
        """Load relevant weather locations."""

        dataframe = self.grid_provider.get_weather_target_grids(
            start_date,
            end_date,
        )

        required_columns = {
            "grid_id",
            "centroid_latitude",
            "centroid_longitude",
        }

        missing_columns = required_columns - set(dataframe.columns)

        if missing_columns:
            raise ValueError(f"Missing grid columns: {sorted(missing_columns)}.")

        if dataframe[list(required_columns)].isna().any().any():
            raise ValueError("Missing grid IDs or coordinates.")

        if dataframe["grid_id"].duplicated().any():
            raise ValueError("Duplicate target grid IDs.")

        locations = [
            WeatherLocation(
                grid_id=str(row.grid_id),
                latitude=float(row.centroid_latitude),
                longitude=float(row.centroid_longitude),
            )
            for row in dataframe.itertuples(index=False)
        ]

        return sorted(
            locations,
            key=lambda location: location.grid_id,
        )

    def build_data_key(
        self,
        location: WeatherLocation,
        month_start: date,
    ) -> str:
        """Build the deterministic weather data key."""

        grid_id = quote(
            location.grid_id,
            safe="",
        )

        return (
            f"{self.raw_prefix}/weather/"
            f"year={month_start.year}/"
            f"month={month_start.month:02d}/"
            f"{grid_id}.parquet"
        )

    def build_metadata_key(
        self,
        location: WeatherLocation,
        month_start: date,
    ) -> str:
        """Build the weather metadata key."""

        grid_id = quote(
            location.grid_id,
            safe="",
        )

        return (
            f"{self.raw_prefix}/metadata/weather/"
            f"year={month_start.year}/"
            f"month={month_start.month:02d}/"
            f"{grid_id}.json"
        )

    def build_config_hash(
        self,
        location: WeatherLocation,
    ) -> str:
        """Fingerprint the weather extraction settings."""

        configuration = {
            "grid_id": location.grid_id,
            "latitude": location.latitude,
            "longitude": location.longitude,
            "weather_model": self.model,
            "timezone": self.timezone,
            "weather_variables": sorted(WEATHER_VARIABLES),
            "temperature_unit": "celsius",
            "precipitation_unit": "mm",
            "wind_speed_unit": "kmh",
            "schema_version": SCHEMA_VERSION,
            "extraction_source": "open_meteo_archive",
        }

        serialized = json.dumps(
            configuration,
            sort_keys=True,
            allow_nan=False,
        )

        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def is_grid_month_complete(
        self,
        location: WeatherLocation,
        start_date: date,
        end_date: date,
    ) -> bool:
        """Check whether a grid-month was stored successfully."""

        data_key = self.build_data_key(
            location,
            start_date,
        )

        metadata_key = self.build_metadata_key(
            location,
            start_date,
        )

        if not self.storage.object_exists(data_key):
            return False

        if not self.storage.object_exists(metadata_key):
            return False

        metadata = self.storage.read_json(metadata_key)

        expected_rows = (end_date - start_date).days + 1

        return (
            metadata.get("status") == "success"
            and metadata.get("grid_id") == location.grid_id
            and metadata.get("config_hash") == self.build_config_hash(location)
            and metadata.get("period_start") == start_date.isoformat()
            and metadata.get("period_end") == end_date.isoformat()
            and metadata.get("weather_row_count") == expected_rows
            and metadata.get("data_key") == data_key
            and metadata.get("schema_version") == SCHEMA_VERSION
        )

    def get_pending_locations(
        self,
        locations: list[WeatherLocation],
        start_date: date,
        end_date: date,
        overwrite: bool = False,
    ) -> list[WeatherLocation]:
        """Return locations requiring extraction."""

        if overwrite:
            return locations.copy()

        pending_locations = []

        for location in locations:
            if not self.is_grid_month_complete(
                location,
                start_date,
                end_date,
            ):
                pending_locations.append(location)

        return pending_locations

    def write_grid_month(
        self,
        dataframe: pd.DataFrame,
        location: WeatherLocation,
        start_date: date,
        end_date: date,
    ) -> str:
        """Store validated weather data and metadata."""

        data_key = self.build_data_key(
            location,
            start_date,
        )

        metadata_key = self.build_metadata_key(
            location,
            start_date,
        )

        metadata = {
            "status": "in_progress",
            "grid_id": location.grid_id,
            "period_start": start_date.isoformat(),
            "period_end": end_date.isoformat(),
            "config_hash": self.build_config_hash(location),
            "schema_version": SCHEMA_VERSION,
            "weather_model": self.model,
            "timezone": self.timezone,
            "requested_latitude": location.latitude,
            "requested_longitude": location.longitude,
            "data_key": data_key,
            "started_at": datetime.now(UTC).isoformat(),
        }

        self.storage.write_json(
            data=metadata,
            key=metadata_key,
        )

        try:
            self.storage.write_parquet(
                dataframe=dataframe,
                key=data_key,
                schema=WEATHER_SCHEMA,
            )

            missing_values = {
                column: int(dataframe[column].isna().sum())
                for column in WEATHER_VARIABLES
            }

            completed_metadata = {
                **metadata,
                "status": "success",
                "weather_row_count": len(dataframe),
                "missing_values": missing_values,
                "completed_at": (datetime.now(UTC).isoformat()),
            }

            self.storage.write_json(
                data=completed_metadata,
                key=metadata_key,
            )

        except Exception:
            failed_metadata = {
                **metadata,
                "status": "failed",
                "failed_at": datetime.now(UTC).isoformat(),
            }

            try:
                self.storage.write_json(
                    data=failed_metadata,
                    key=metadata_key,
                )

            except Exception:
                logger.exception("Unable to write failure metadata.")

            raise

        logger.debug(
            "Stored %s weather rows for %s",
            len(dataframe),
            location.grid_id,
        )

        return data_key

    def extract_batch(
        self,
        locations: list[WeatherLocation],
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        """Extract and validate one weather batch."""

        raw_data = self.weather_api.fetch_daily_weather(
            locations=locations,
            start_date=start_date,
            end_date=end_date,
        )

        normalized = normalize_weather(
            dataframe=raw_data,
            expected_grid_ids={location.grid_id for location in locations},
            start_date=start_date,
            end_date=end_date,
        )

        if not normalized["weather_model"].eq(self.model).all():
            raise ValueError("Unexpected weather model.")

        if not normalized["timezone"].eq(self.timezone).all():
            raise ValueError("Unexpected weather timezone.")

        return normalized

    def process_month(
        self,
        start_date: date,
        end_date: date,
        result: WeatherIngestionResult,
        overwrite: bool = False,
    ) -> None:
        """Process weather data for one calendar month."""

        locations = self.load_locations(
            start_date,
            end_date,
        )

        result.requested_grid_months += len(locations)

        if not locations:
            result.empty_months += 1

            logger.info(
                "No target grids for %s to %s",
                start_date,
                end_date,
            )

            return

        pending_locations = self.get_pending_locations(
            locations=locations,
            start_date=start_date,
            end_date=end_date,
            overwrite=overwrite,
        )

        skipped_count = len(locations) - len(pending_locations)

        result.skipped_grid_months += skipped_count

        logger.info(
            "Month %s: %s target grids, %s skipped, %s pending",
            start_date.strftime("%Y-%m"),
            len(locations),
            skipped_count,
            len(pending_locations),
        )

        for batch in batched(
            pending_locations,
            self.batch_size,
        ):
            if result.batch_requests > 0 and self.request_interval_seconds > 0:
                time.sleep(self.request_interval_seconds)

            result.batch_requests += 1

            dataframe = self.extract_batch(
                locations=list(batch),
                start_date=start_date,
                end_date=end_date,
            )

            grid_groups = {
                grid_id: group.reset_index(drop=True)
                for grid_id, group in dataframe.groupby(
                    "grid_id",
                    sort=False,
                )
            }

            for location in batch:
                grid_data = grid_groups[location.grid_id]

                data_key = self.write_grid_month(
                    dataframe=grid_data,
                    location=location,
                    start_date=start_date,
                    end_date=end_date,
                )

                result.processed_grid_months += 1

                result.weather_rows_written += len(grid_data)

                result.written_keys.append(data_key)

            logger.info(
                "Processed %s/%s pending grid-months",
                result.processed_grid_months,
                (result.requested_grid_months - result.skipped_grid_months),
            )

    def run(
        self,
        start_date: date,
        end_date: date,
        overwrite: bool = False,
    ) -> WeatherIngestionResult:
        """Run historical weather ingestion."""

        self.validate_date_range(
            start_date,
            end_date,
        )

        result = WeatherIngestionResult()

        logger.info(
            "Starting weather ingestion: %s to %s, overwrite=%s",
            start_date,
            end_date,
            overwrite,
        )

        for month_start, month_end in iter_month_ranges(
            start_date,
            end_date,
        ):
            result.requested_months += 1

            self.process_month(
                start_date=month_start,
                end_date=month_end,
                result=result,
                overwrite=overwrite,
            )

        logger.info(
            "Weather ingestion completed: "
            "months=%s, processed=%s, skipped=%s, "
            "weather_rows=%s, batches=%s",
            result.requested_months,
            result.processed_grid_months,
            result.skipped_grid_months,
            result.weather_rows_written,
            result.batch_requests,
        )

        return result
