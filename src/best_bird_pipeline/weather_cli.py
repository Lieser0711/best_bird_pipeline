"""Command-line interface for the Open-Meteo weather ingestion pipeline."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict
from datetime import date
from pathlib import Path

from best_bird_pipeline.config import (
    WeatherRunConfig,
    get_settings,
    load_weather_config,
)
from best_bird_pipeline.extract.open_meteo_api import (
    OpenMeteoAPI,
)
from best_bird_pipeline.extract.open_meteo_client import (
    OpenMeteoClient,
)
from best_bird_pipeline.pipelines.ingest_weather import (
    WeatherGridProvider,
    WeatherIngestionPipeline,
    WeatherIngestionResult,
)
from best_bird_pipeline.storage.duckdb import (
    DuckDBStorage,
    LimitedGridProvider,
)
from best_bird_pipeline.storage.s3 import S3Storage
from best_bird_pipeline.utils.logger import (
    configure_logging,
)

logger = logging.getLogger(__name__)


def parse_args(
    argv: list[str] | None = None,
) -> argparse.Namespace:
    """Parse weather ingestion CLI arguments."""

    parser = argparse.ArgumentParser(
        description=("Ingest historical daily weather from Open-Meteo into S3."),
    )

    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/weather_config.json"),
        help="Path to weather run configuration.",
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
        help="Overwrite existing weather data.",
    )

    parser.add_argument(
        "--raw-prefix",
        type=str,
        default=None,
        help="Override the configured S3 raw prefix.",
    )

    parser.add_argument(
        "--max-grids",
        type=int,
        default=None,
        help="Limit target grids per month for testing.",
    )

    args = parser.parse_args(argv)

    if args.max_grids is not None and args.max_grids < 1:
        parser.error("--max-grids must be positive.")

    return args


def resolve_run_config(
    args: argparse.Namespace,
) -> WeatherRunConfig:
    """Merge JSON configuration with CLI overrides."""

    base_config = load_weather_config(args.config)

    config_data = base_config.model_dump()

    for field in [
        "start_date",
        "end_date",
        "overwrite",
    ]:
        value = getattr(args, field)

        if value is not None:
            config_data[field] = value

    return WeatherRunConfig.model_validate(config_data)


def run_pipeline(
    run_config: WeatherRunConfig,
    raw_prefix: str | None = None,
    max_grids: int | None = None,
) -> WeatherIngestionResult:
    """Initialize and execute weather ingestion."""

    settings = get_settings()

    prefix = raw_prefix if raw_prefix is not None else settings.s3_raw_prefix

    prefix = prefix.strip("/")

    if not prefix.strip():
        raise ValueError("Raw prefix must not be empty.")

    if max_grids is not None:
        if max_grids < 1:
            raise ValueError("Grid limit must be positive.")

        if not prefix.startswith("sandbox/"):
            raise ValueError("Limited grid runs require a sandbox prefix.")

    duckdb_storage = DuckDBStorage(
        database_path=settings.duckdb_path,
    )

    grid_provider: WeatherGridProvider = duckdb_storage

    if max_grids is not None:
        grid_provider = LimitedGridProvider(
            storage=duckdb_storage,
            limit=max_grids,
        )

    s3_storage = S3Storage(
        bucket_name=settings.s3_bucket_name,
        region_name=settings.aws_region,
    )

    with OpenMeteoClient(settings) as client:
        weather_api = OpenMeteoAPI(
            client=client,
            settings=settings,
        )

        pipeline = WeatherIngestionPipeline(
            weather_api=weather_api,
            grid_provider=grid_provider,
            storage=s3_storage,
            settings=settings,
            raw_prefix=prefix,
        )

        result = pipeline.run(
            start_date=run_config.start_date,
            end_date=run_config.end_date,
            overwrite=run_config.overwrite,
        )

    return result


def main(
    argv: list[str] | None = None,
) -> int:
    """Weather ingestion CLI entry point."""

    args = parse_args(argv)

    configure_logging()

    try:
        run_config = resolve_run_config(args)

        logger.info(
            "Starting weather CLI with config: %s",
            run_config.model_dump(),
        )

        result = run_pipeline(
            run_config=run_config,
            raw_prefix=args.raw_prefix,
            max_grids=args.max_grids,
        )

        logger.info(
            "Weather ingestion result: %s",
            asdict(result),
        )

    except Exception:
        logger.exception("Weather ingestion failed.")

        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
