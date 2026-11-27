"""Command-line interface for the GBIF ingestion pipeline."""

import argparse
import logging
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pandas as pd

from best_bird_pipeline.config import (
    RunConfig,
    SpeciesConfig,
    get_settings,
    load_run_config,
    load_species_config,
)
from best_bird_pipeline.extract.gbif_api import GBIFSearchAPI
from best_bird_pipeline.extract.gbif_batch import GBIFBatchAPI
from best_bird_pipeline.extract.gbif_client import GBIFClient
from best_bird_pipeline.pipelines.ingest_gbif import (
    BatchFetcher,
    GBIFIngestionPipeline,
    IngestionResult,
)
from best_bird_pipeline.storage.s3 import S3Storage
from best_bird_pipeline.utils.logger import configure_logging

logger = logging.getLogger(__name__)

def parse_args(
    argv: list[str] | None = None,
) -> argparse.Namespace:
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(
        description="Run the GBIF ingestion pipeline."
    )

    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/run_config.json"),
        help="Path to the run configuration file.",
    )

    parser.add_argument(
        "--species-config",
        type=Path,
        default=Path("config/species.json"),
        help="Path to the species configuration file.",
    )

    parser.add_argument(
        "--start-date",
        type=date.fromisoformat,
        default=None,
        help="Start date in YYYY-MM-DD format.",
    )

    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        default=None,
        help="End date in YYYY-MM-DD format.",
    )

    parser.add_argument(
        "--overwrite",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Overwrite previously ingested data.",
    )

    parser.add_argument(
        "--raw-prefix",
        type=str,
        default=None,
        help="Override the configured S3 raw data prefix.",
    )

    return parser.parse_args(argv)

def resolve_run_config(
    args: argparse.Namespace,
) -> RunConfig:
    """Merge JSON configuration with CLI overrides."""

    base_config = load_run_config(args.config)

    config_data = base_config.model_dump()

    for field in ("start_date", "end_date", "overwrite"):
        value = getattr(args, field)

        if value is not None:
            config_data[field] = value

    return RunConfig.model_validate(config_data)

def create_batch_fetcher(
    batch_api: GBIFBatchAPI,
) -> BatchFetcher:
    """Create an adapter for the GBIF Batch API."""

    def batch_fetcher(
        start_date: date,
        end_date: date,
        taxon_keys: dict[str, int],
    ) -> tuple[pd.DataFrame, str]:

        download_key = batch_api.submit_download(
            start_date=start_date,
            end_date=end_date,
            taxon_keys=taxon_keys,
        )

        dataframe, _ = batch_api.fetch_download(
            download_key
        )

        return dataframe, download_key

    return batch_fetcher

def run_pipeline(
    run_config: RunConfig,
    species_config: SpeciesConfig,
    raw_prefix: str | None = None,
) -> IngestionResult:
    """Initialize dependencies and execute the pipeline."""

    if species_config.country != "DE":
        raise ValueError(
            "Currently, only Germany (DE) is supported."
        )

    settings = get_settings()

    scientific_names = [
        species.scientific_name
        for species in species_config.species
    ]

    storage = S3Storage(
        bucket_name=settings.s3_bucket_name,
        region_name=settings.aws_region,
    )

    prefix = (
        raw_prefix
        if raw_prefix is not None
        else settings.s3_raw_prefix
    )

    if not prefix.strip("/").strip():
        raise ValueError("S3 prefix must not be empty.")

    with GBIFClient(settings) as client:

        search_api = GBIFSearchAPI(client)

        batch_api = GBIFBatchAPI(
            client=client,
            settings=settings,
        )

        batch_fetcher = create_batch_fetcher(
            batch_api
        )

        pipeline = GBIFIngestionPipeline(
            search_api=search_api,
            batch_fetcher=batch_fetcher,
            storage=storage,
            raw_prefix=prefix,
        )

        result = pipeline.run(
            start_date=run_config.start_date,
            end_date=run_config.end_date,
            scientific_names=scientific_names,
            overwrite=run_config.overwrite,
        )

    return result

def main(
    argv: list[str] | None = None,
) -> int:
    """Run the GBIF ingestion command."""

    args = parse_args(argv)

    configure_logging()

    try:
        run_config = resolve_run_config(args)

        species_config = load_species_config(
            args.species_config
        )

        logger.info(
            "Starting GBIF ingestion: %s to %s",
            run_config.start_date,
            run_config.end_date,
        )

        result = run_pipeline(
            run_config=run_config,
            species_config=species_config,
            raw_prefix=args.raw_prefix,
        )

        logger.info(
            "Pipeline completed successfully: %s",
            asdict(result),
        )

    except Exception:
        logger.exception("GBIF ingestion failed.")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())