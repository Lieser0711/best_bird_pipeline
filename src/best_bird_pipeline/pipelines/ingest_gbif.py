"""Orchestrate GBIF occurrence ingestion into S3."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Protocol

import pandas as pd

from best_bird_pipeline.extract.gbif_api import (
    GBIFSearchAPI,
    GBIFSearchLimitError,
)
from best_bird_pipeline.extract.gbif_schema import (
    GBIF_SCHEMA,
    ExtractionSource,
    create_empty_dataframe,
    normalize_batch,
    normalize_search,
)
from best_bird_pipeline.storage.s3 import S3Storage
from best_bird_pipeline.utils.dates import (
    group_consecutive_dates,
    iter_dates,
    iter_month_ranges,
)

logger = logging.getLogger(__name__)


class BatchFetcher(Protocol):
    """Interface for fetching GBIF batch observations."""

    def __call__(
        self,
        start_date: date,
        end_date: date,
        taxon_keys: dict[str, int],
    ) -> tuple[pd.DataFrame, str]: ...


@dataclass
class IngestionResult:
    """Summary of a GBIF ingestion run."""

    requested_days: int = 0
    processed_days: int = 0
    skipped_days: int = 0
    empty_days: int = 0
    observations_written: int = 0

    search_requests: int = 0
    batch_requests: int = 0

    written_keys: list[str] = field(default_factory=list)


class GBIFIngestionPipeline:
    """Ingest standardized GBIF observations into S3."""

    def __init__(
        self,
        search_api: GBIFSearchAPI,
        batch_fetcher: BatchFetcher,
        storage: S3Storage,
        raw_prefix: str = "raw",
    ) -> None:

        self.search_api = search_api
        self.batch_fetcher = batch_fetcher
        self.storage = storage
        self.raw_prefix = raw_prefix.strip("/")

    def build_data_key(
        self,
        observation_date: date,
    ) -> str:
        """Build the S3 key for a daily Parquet file."""

        return (
            f"{self.raw_prefix}/gbif/"
            f"year={observation_date.year}/"
            f"month={observation_date.month:02d}/"
            f"{observation_date.isoformat()}.parquet"
        )

    def build_metadata_key(
        self,
        observation_date: date,
    ) -> str:
        """Build the S3 key for daily ingestion metadata."""

        return (
            f"{self.raw_prefix}/metadata/gbif/"
            f"year={observation_date.year}/"
            f"month={observation_date.month:02d}/"
            f"{observation_date.isoformat()}.json"
        )

    @staticmethod
    def build_config_hash(
        taxon_keys: dict[str, int],
    ) -> str:
        """Create a fingerprint of the extraction configuration."""

        configuration = {
            "taxon_keys": sorted(set(taxon_keys.values())),
            "country": "DE",
            "has_coordinate": True,
            "has_geospatial_issue": False,
            "occurrence_status": "PRESENT",
            "require_complete_date": True,
            "schema_version": 1,
        }

        serialized = json.dumps(
            configuration,
            sort_keys=True,
        )

        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def is_day_complete(
        self,
        observation_date: date,
        config_hash: str,
    ) -> bool:
        """Check whether a day was successfully ingested."""

        data_key = self.build_data_key(observation_date)

        metadata_key = self.build_metadata_key(observation_date)

        if not self.storage.object_exists(data_key):
            return False

        if not self.storage.object_exists(metadata_key):
            return False

        metadata = self.storage.read_json(metadata_key)

        return (
            metadata.get("status") == "success"
            and metadata.get("config_hash") == config_hash
            and metadata.get("observation_date") == observation_date.isoformat()
        )

    def get_pending_dates(
        self,
        start_date: date,
        end_date: date,
        config_hash: str,
        overwrite: bool = False,
    ) -> list[date]:
        """Determine which dates require ingestion."""

        pending_dates = []

        for observation_date in iter_dates(
            start_date,
            end_date,
        ):
            if overwrite:
                pending_dates.append(observation_date)
                continue

            if not self.is_day_complete(
                observation_date,
                config_hash,
            ):
                pending_dates.append(observation_date)

        return pending_dates

    def extract_search(
        self,
        observation_date: date,
        taxon_keys: dict[str, int],
    ) -> pd.DataFrame:
        """Extract and normalize daily Search API data."""

        logger.info(
            "Extracting Search API data for %s",
            observation_date,
        )

        raw_data = self.search_api.fetch_daily_observations(
            observation_date=observation_date,
            taxon_keys=taxon_keys,
        )

        return normalize_search(
            dataframe=raw_data,
            observation_date=observation_date,
        )

    def extract_batch(
        self,
        start_date: date,
        end_date: date,
        taxon_keys: dict[str, int],
    ) -> tuple[pd.DataFrame, str]:
        """Extract and normalize Batch API data."""

        logger.info(
            "Extracting Batch API data from %s to %s",
            start_date,
            end_date,
        )

        raw_data, download_key = self.batch_fetcher(
            start_date,
            end_date,
            taxon_keys,
        )

        normalized = normalize_batch(
            dataframe=raw_data,
            start_date=start_date,
            end_date=end_date,
            download_key=download_key,
        )

        return normalized, download_key

    def write_daily_data(
        self,
        dataframe: pd.DataFrame,
        observation_date: date,
        source: ExtractionSource,
        config_hash: str,
        download_key: str | None = None,
    ) -> str:
        """Write daily observations and metadata to S3."""

        data_key = self.build_data_key(observation_date)

        metadata_key = self.build_metadata_key(observation_date)

        metadata = {
            "status": "in_progress",
            "observation_date": (observation_date.isoformat()),
            "config_hash": config_hash,
            "extraction_source": source,
            "download_key": download_key,
            "data_key": data_key,
            "schema_version": 1,
        }

        # Invalidate any previous completion marker
        self.storage.write_json(
            data=metadata,
            key=metadata_key,
        )

        self.storage.write_parquet(
            dataframe=dataframe,
            key=data_key,
            schema=GBIF_SCHEMA,
        )

        completed_metadata = {
            **metadata,
            "status": "success",
            "observation_count": len(dataframe),
            "completed_at": datetime.now(UTC).isoformat(),
        }

        self.storage.write_json(
            data=completed_metadata,
            key=metadata_key,
        )

        logger.info(
            "Stored %s observations for %s",
            len(dataframe),
            observation_date,
        )

        return data_key

    def write_date_range(
        self,
        dataframe: pd.DataFrame,
        start_date: date,
        end_date: date,
        source: ExtractionSource,
        config_hash: str,
        result: IngestionResult,
        download_key: str | None = None,
    ) -> None:
        """Split observations into daily Parquet files."""

        daily_groups = {
            observation_date: group
            for observation_date, group in dataframe.groupby("observation_date")
        }

        for observation_date in iter_dates(
            start_date,
            end_date,
        ):
            daily_data = daily_groups.get(observation_date)

            if daily_data is None:
                daily_data = create_empty_dataframe()

            data_key = self.write_daily_data(
                dataframe=daily_data,
                observation_date=observation_date,
                source=source,
                config_hash=config_hash,
                download_key=download_key,
            )

            result.processed_days += 1
            result.observations_written += len(daily_data)
            result.written_keys.append(data_key)

            if daily_data.empty:
                result.empty_days += 1

    def run(
        self,
        start_date: date,
        end_date: date,
        scientific_names: list[str],
        overwrite: bool = False,
    ) -> IngestionResult:
        """Run the GBIF ingestion pipeline."""

        if start_date > end_date:
            raise ValueError("Invalid ingestion date range.")

        if not scientific_names:
            raise ValueError("At least one species is required.")

        logger.info(
            "Starting GBIF ingestion: %s to %s",
            start_date,
            end_date,
        )

        result = IngestionResult(requested_days=(end_date - start_date).days + 1)

        # 1. Resolve GBIF taxon keys
        taxon_keys = self.search_api.resolve_taxon_keys(scientific_names)

        # 2. Generate configuration fingerprint
        config_hash = self.build_config_hash(taxon_keys)

        # 3. Determine missing dates
        pending_dates = self.get_pending_dates(
            start_date=start_date,
            end_date=end_date,
            config_hash=config_hash,
            overwrite=overwrite,
        )

        result.skipped_days = result.requested_days - len(pending_dates)

        if not pending_dates:
            logger.info("All requested dates already processed.")
            return result

        # 4. Group missing dates
        pending_ranges = group_consecutive_dates(pending_dates)

        # 5. Process each missing range
        for range_start, range_end in pending_ranges:
            # Limit batch downloads to monthly ranges
            for period_start, period_end in iter_month_ranges(
                range_start,
                range_end,
            ):
                download_key = None

                if period_start == period_end:
                    result.search_requests += 1

                    try:
                        dataframe = self.extract_search(
                            observation_date=period_start,
                            taxon_keys=taxon_keys,
                        )

                        source = "gbif_search"

                    except GBIFSearchLimitError:
                        logger.warning(
                            "Search limit exceeded. Falling back to Batch API."
                        )

                        result.batch_requests += 1

                        dataframe, download_key = self.extract_batch(
                            start_date=period_start,
                            end_date=period_end,
                            taxon_keys=taxon_keys,
                        )

                        source = "gbif_batch"

                else:
                    result.batch_requests += 1

                    dataframe, download_key = self.extract_batch(
                        start_date=period_start,
                        end_date=period_end,
                        taxon_keys=taxon_keys,
                    )

                    source = "gbif_batch"

                # 6. Store daily files
                self.write_date_range(
                    dataframe=dataframe,
                    start_date=period_start,
                    end_date=period_end,
                    source=source,
                    config_hash=config_hash,
                    result=result,
                    download_key=download_key,
                )

        logger.info(
            "GBIF ingestion completed: %s",
            result,
        )

        return result
