"""Command-line interface for GBIF availability monitoring."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict
from datetime import date
from pathlib import Path

from best_bird_pipeline.config import (
    MonitoringConfig,
    SpeciesConfig,
    get_settings,
    load_monitoring_config,
    load_species_config,
)
from best_bird_pipeline.extract.gbif_api import GBIFSearchAPI
from best_bird_pipeline.extract.gbif_availability import (
    GBIFAvailabilityAPI,
)
from best_bird_pipeline.extract.gbif_client import GBIFClient
from best_bird_pipeline.pipelines.monitor_availability import (
    GBIFAvailabilityPipeline,
    MonitoringResult,
)
from best_bird_pipeline.storage.s3 import S3Storage
from best_bird_pipeline.utils.logger import configure_logging

logger = logging.getLogger(__name__)


def parse_args(
    argv: list[str] | None = None,
) -> argparse.Namespace:
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(
        description="Monitor GBIF occurrence availability."
    )

    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/monitoring_config.json"),
        help="Path to monitoring configuration.",
    )

    parser.add_argument(
        "--species-config",
        type=Path,
        default=Path("config/species.json"),
        help="Path to species configuration.",
    )

    parser.add_argument(
        "--granularity",
        choices=["daily", "monthly"],
        default=None,
        help="Monitoring granularity.",
    )

    parser.add_argument(
        "--lookback-days",
        type=int,
        default=None,
        help="Number of days for daily monitoring.",
    )

    parser.add_argument(
        "--history-start",
        type=date.fromisoformat,
        default=None,
        help="Start of monthly monitoring (YYYY-MM-DD).",
    )

    parser.add_argument(
        "--overwrite",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Overwrite an existing monitoring snapshot.",
    )

    parser.add_argument(
        "--monitoring-prefix",
        type=str,
        default=None,
        help="Override the S3 monitoring prefix.",
    )

    return parser.parse_args(argv)


def resolve_monitoring_config(
    args: argparse.Namespace,
) -> MonitoringConfig:
    """Merge file configuration with CLI overrides."""

    base_config = load_monitoring_config(args.config)

    configuration = base_config.model_dump()

    override_fields = (
        "granularity",
        "lookback_days",
        "history_start",
        "overwrite",
    )

    for field in override_fields:
        value = getattr(args, field)

        if value is not None:
            configuration[field] = value

    return MonitoringConfig.model_validate(configuration)


def run_pipeline(
    monitoring_config: MonitoringConfig,
    species_config: SpeciesConfig,
    monitoring_prefix: str | None = None,
) -> MonitoringResult:
    """Initialize dependencies and execute monitoring."""

    if species_config.country != "DE":
        raise ValueError("Only Germany is currently supported.")

    settings = get_settings()

    scientific_names = [species.scientific_name for species in species_config.species]

    prefix = (
        settings.s3_monitoring_prefix
        if monitoring_prefix is None
        else monitoring_prefix
    )

    prefix = prefix.strip().strip("/")

    if not prefix.strip():
        raise ValueError("Monitoring prefix must not be empty.")

    storage = S3Storage(
        bucket_name=settings.s3_bucket_name,
        region_name=settings.aws_region,
    )

    with GBIFClient(settings) as client:
        search_api = GBIFSearchAPI(client)

        availability_api = GBIFAvailabilityAPI(client)

        pipeline = GBIFAvailabilityPipeline(
            search_api=search_api,
            availability_api=availability_api,
            storage=storage,
            monitoring_prefix=prefix,
        )

        return pipeline.run(
            scientific_names=scientific_names,
            granularity=monitoring_config.granularity,
            lookback_days=monitoring_config.lookback_days,
            history_start=monitoring_config.history_start,
            overwrite=monitoring_config.overwrite,
        )


def main(
    argv: list[str] | None = None,
) -> int:
    """Run the monitoring CLI."""

    args = parse_args(argv)

    configure_logging()

    try:
        monitoring_config = resolve_monitoring_config(args)

        species_config = load_species_config(args.species_config)

        logger.info(
            "Starting GBIF availability monitoring: %s",
            monitoring_config.model_dump(mode="json"),
        )

        result = run_pipeline(
            monitoring_config=monitoring_config,
            species_config=species_config,
            monitoring_prefix=args.monitoring_prefix,
        )

        logger.info(
            "Monitoring result: %s",
            asdict(result),
        )

    except Exception:
        logger.exception("GBIF availability monitoring failed.")

        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
