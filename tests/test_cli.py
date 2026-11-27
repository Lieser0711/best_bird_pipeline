"""Unit tests for the GBIF command-line interface."""

import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest
from pydantic import ValidationError

from best_bird_pipeline.cli import (
    create_batch_fetcher,
    main,
    parse_args,
    resolve_run_config,
    run_pipeline,
)
from best_bird_pipeline.config import (
    RunConfig,
    Settings,
    SpeciesConfig,
)
from best_bird_pipeline.extract.gbif_batch import GBIFBatchAPI
from best_bird_pipeline.pipelines.ingest_gbif import IngestionResult


@pytest.fixture
def settings():
    """Provide isolated application settings."""

    return Settings(
        _env_file=None,
        s3_bucket_name="test-bucket",
        aws_region="eu-central-1",
        s3_raw_prefix="raw",
    )


@pytest.fixture
def run_config_path(tmp_path):
    """Create a temporary run configuration file."""

    config_path = tmp_path / "run_config.json"

    config_data = {
        "start_date": "2025-01-01",
        "end_date": "2025-01-31",
        "overwrite": False,
    }

    config_path.write_text(
        json.dumps(config_data),
        encoding="utf-8",
    )

    return config_path


@pytest.fixture
def run_config():
    """Provide a sample pipeline run configuration."""

    return RunConfig(
        start_date=date(2025, 6, 1),
        end_date=date(2025, 6, 7),
        overwrite=False,
    )


@pytest.fixture
def species_config():
    """Provide a sample species configuration."""

    return SpeciesConfig(
        country="DE",
        species=[
            {
                "scientific_name": "Grus grus",
                "common_name": "Kranich",
            },
            {
                "scientific_name": "Turdus merula",
                "common_name": "Amsel",
            },
        ],
    )


@pytest.fixture
def ingestion_result():
    """Provide a successful ingestion result."""

    return IngestionResult(
        requested_days=7,
        processed_days=7,
        observations_written=1000,
        batch_requests=1,
    )


@pytest.fixture
def mocked_dependencies(
    monkeypatch,
    settings,
    ingestion_result,
):
    """Replace external pipeline dependencies."""

    dependencies = {
        "get_settings": Mock(return_value=settings),
        "S3Storage": Mock(),
        "GBIFClient": MagicMock(),
        "GBIFSearchAPI": Mock(),
        "GBIFBatchAPI": Mock(),
        "GBIFIngestionPipeline": Mock(),
    }

    for name, dependency in dependencies.items():
        monkeypatch.setattr(
            f"best_bird_pipeline.cli.{name}",
            dependency,
        )

    pipeline = dependencies["GBIFIngestionPipeline"].return_value

    pipeline.run.return_value = ingestion_result

    return dependencies


@pytest.mark.parametrize(
    "raw_prefix",
    ["", "/", "///", "   "],
)
def test_run_pipeline_invalid_prefix(
    run_config,
    species_config,
    mocked_dependencies,
    raw_prefix,
):
    """Reject empty S3 prefixes."""

    with pytest.raises(
        ValueError,
        match="S3 prefix must not be empty",
    ):
        run_pipeline(
            run_config=run_config,
            species_config=species_config,
            raw_prefix=raw_prefix,
        )

    mocked_dependencies["GBIFIngestionPipeline"].assert_not_called()


@pytest.fixture
def cli_config_files(
    tmp_path,
    run_config,
    species_config,
):
    """Create temporary JSON configuration files."""

    run_path = tmp_path / "run_config.json"
    species_path = tmp_path / "species.json"

    run_path.write_text(
        run_config.model_dump_json(),
        encoding="utf-8",
    )

    species_path.write_text(
        species_config.model_dump_json(),
        encoding="utf-8",
    )

    return [
        "--config",
        str(run_path),
        "--species-config",
        str(species_path),
    ]


def test_parse_args_defaults():
    """Use default values when no arguments are provided."""

    args = parse_args([])

    assert args.config == Path("config/run_config.json")
    assert args.species_config == Path("config/species.json")
    assert args.start_date is None
    assert args.end_date is None
    assert args.overwrite is None
    assert args.raw_prefix is None


def test_parse_args_dates():
    """Parse start and end dates."""

    args = parse_args(
        [
            "--start-date",
            "2025-06-01",
            "--end-date",
            "2025-06-30",
        ]
    )

    assert args.start_date == date(2025, 6, 1)
    assert args.end_date == date(2025, 6, 30)


def test_parse_args_invalid_date():
    """Reject invalid date formats."""

    with pytest.raises(SystemExit) as exc_info:
        parse_args(["--start-date", "invalid-date"])

    assert exc_info.value.code == 2


@pytest.mark.parametrize(
    ("argument", "expected"),
    [
        ("--overwrite", True),
        ("--no-overwrite", False),
    ],
)
def test_parse_args_overwrite(argument, expected):
    """Parse explicit overwrite options."""

    args = parse_args([argument])

    assert args.overwrite is expected


def test_resolve_run_config_from_json(run_config_path):
    """Load run configuration without CLI overrides."""

    args = parse_args(["--config", str(run_config_path)])

    config = resolve_run_config(args)

    assert config.start_date == date(2025, 1, 1)
    assert config.end_date == date(2025, 1, 31)
    assert config.overwrite is False


def test_resolve_run_config_with_overrides(run_config_path):
    """Override JSON configuration with CLI arguments."""

    args = parse_args(
        [
            "--config",
            str(run_config_path),
            "--start-date",
            "2025-01-15",
            "--overwrite",
        ]
    )

    config = resolve_run_config(args)

    assert config.start_date == date(2025, 1, 15)
    assert config.end_date == date(2025, 1, 31)
    assert config.overwrite is True


def test_resolve_run_config_invalid_date_range(run_config_path):
    """Reject invalid date ranges after merging configuration."""

    args = parse_args(
        [
            "--config",
            str(run_config_path),
            "--start-date",
            "2025-02-01",
        ]
    )

    with pytest.raises(ValidationError):
        resolve_run_config(args)


def test_create_batch_fetcher():
    """Submit and fetch a GBIF batch download."""

    batch_api = Mock(spec=GBIFBatchAPI)

    dataframe = pd.DataFrame({"gbifID": ["1001", "1002"]})

    batch_api.submit_download.return_value = "test-key"

    batch_api.fetch_download.return_value = (
        dataframe,
        {"totalRecords": 2},
    )

    batch_fetcher = create_batch_fetcher(batch_api)

    start_date = date(2025, 6, 1)
    end_date = date(2025, 6, 7)
    taxon_keys = {"Grus grus": 1001}

    result, download_key = batch_fetcher(
        start_date,
        end_date,
        taxon_keys,
    )

    batch_api.submit_download.assert_called_once_with(
        start_date=start_date,
        end_date=end_date,
        taxon_keys=taxon_keys,
    )

    batch_api.fetch_download.assert_called_once_with("test-key")

    pd.testing.assert_frame_equal(result, dataframe)

    assert download_key == "test-key"


def test_batch_fetcher_submission_failure():
    """Propagate download submission errors."""

    batch_api = Mock(spec=GBIFBatchAPI)

    batch_api.submit_download.side_effect = RuntimeError("Submission failed.")

    batch_fetcher = create_batch_fetcher(batch_api)

    with pytest.raises(
        RuntimeError,
        match="Submission failed",
    ):
        batch_fetcher(
            date(2025, 6, 1),
            date(2025, 6, 7),
            {"Grus grus": 1001},
        )

    batch_api.fetch_download.assert_not_called()


def test_batch_fetcher_download_failure():
    """Propagate download retrieval errors."""

    batch_api = Mock(spec=GBIFBatchAPI)

    batch_api.submit_download.return_value = "test-key"

    batch_api.fetch_download.side_effect = RuntimeError("Download failed.")

    batch_fetcher = create_batch_fetcher(batch_api)

    with pytest.raises(
        RuntimeError,
        match="Download failed",
    ):
        batch_fetcher(
            date(2025, 6, 1),
            date(2025, 6, 7),
            {"Grus grus": 1001},
        )

    batch_api.fetch_download.assert_called_once_with("test-key")


def test_run_pipeline(
    run_config,
    species_config,
    settings,
    ingestion_result,
    mocked_dependencies,
):
    """Initialize dependencies and execute ingestion."""

    result = run_pipeline(
        run_config=run_config,
        species_config=species_config,
    )

    assert result == ingestion_result

    mocked_dependencies["S3Storage"].assert_called_once_with(
        bucket_name="test-bucket",
        region_name="eu-central-1",
    )

    mocked_dependencies["GBIFClient"].assert_called_once_with(settings)

    client = mocked_dependencies["GBIFClient"].return_value.__enter__.return_value

    mocked_dependencies["GBIFSearchAPI"].assert_called_once_with(client)

    mocked_dependencies["GBIFBatchAPI"].assert_called_once_with(
        client=client,
        settings=settings,
    )

    pipeline_constructor = mocked_dependencies["GBIFIngestionPipeline"]

    pipeline_constructor.assert_called_once()

    kwargs = pipeline_constructor.call_args.kwargs

    assert kwargs["raw_prefix"] == "raw"

    assert kwargs["storage"] is mocked_dependencies["S3Storage"].return_value

    assert kwargs["search_api"] is mocked_dependencies["GBIFSearchAPI"].return_value

    assert callable(kwargs["batch_fetcher"])

    pipeline = pipeline_constructor.return_value

    pipeline.run.assert_called_once_with(
        start_date=date(2025, 6, 1),
        end_date=date(2025, 6, 7),
        scientific_names=[
            "Grus grus",
            "Turdus merula",
        ],
        overwrite=False,
    )

    mocked_dependencies["GBIFClient"].return_value.__exit__.assert_called_once()


def test_run_pipeline_prefix_override(
    run_config,
    species_config,
    mocked_dependencies,
):
    """Use the explicitly provided S3 prefix."""

    run_pipeline(
        run_config=run_config,
        species_config=species_config,
        raw_prefix="sandbox/test",
    )

    kwargs = mocked_dependencies["GBIFIngestionPipeline"].call_args.kwargs

    assert kwargs["raw_prefix"] == "sandbox/test"


def test_run_pipeline_unsupported_country(
    run_config,
    species_config,
    mocked_dependencies,
):
    """Reject countries not supported by the pipeline."""

    species_config.country = "FR"

    with pytest.raises(
        ValueError,
        match="only Germany",
    ):
        run_pipeline(
            run_config=run_config,
            species_config=species_config,
        )

    mocked_dependencies["get_settings"].assert_not_called()


def test_run_pipeline_failure(
    run_config,
    species_config,
    mocked_dependencies,
):
    """Release resources after an ingestion failure."""

    pipeline = mocked_dependencies["GBIFIngestionPipeline"].return_value

    pipeline.run.side_effect = RuntimeError("Ingestion failed.")

    with pytest.raises(
        RuntimeError,
        match="Ingestion failed",
    ):
        run_pipeline(
            run_config=run_config,
            species_config=species_config,
        )

    mocked_dependencies["GBIFClient"].return_value.__exit__.assert_called_once()


def test_main_success(
    monkeypatch,
    cli_config_files,
    ingestion_result,
    run_config,
    species_config,
):
    """Return exit code zero after successful ingestion."""

    mocked_run = Mock(return_value=ingestion_result)

    mocked_logging = Mock()

    monkeypatch.setattr(
        "best_bird_pipeline.cli.run_pipeline",
        mocked_run,
    )

    monkeypatch.setattr(
        "best_bird_pipeline.cli.configure_logging",
        mocked_logging,
    )

    exit_code = main(cli_config_files + ["--raw-prefix", "sandbox/test"])

    assert exit_code == 0

    mocked_logging.assert_called_once()

    mocked_run.assert_called_once_with(
        run_config=run_config,
        species_config=species_config,
        raw_prefix="sandbox/test",
    )


def test_main_pipeline_failure(
    monkeypatch,
    cli_config_files,
    caplog,
):
    """Return exit code one when ingestion fails."""

    mocked_run = Mock(side_effect=RuntimeError("Ingestion failed."))

    monkeypatch.setattr(
        "best_bird_pipeline.cli.run_pipeline",
        mocked_run,
    )

    monkeypatch.setattr(
        "best_bird_pipeline.cli.configure_logging",
        Mock(),
    )

    exit_code = main(cli_config_files)

    assert exit_code == 1

    assert "GBIF ingestion failed" in caplog.text
    assert "Ingestion failed" in caplog.text


def test_main_missing_config(
    monkeypatch,
    tmp_path,
    caplog,
):
    """Handle missing configuration files."""

    mocked_run = Mock()

    monkeypatch.setattr(
        "best_bird_pipeline.cli.run_pipeline",
        mocked_run,
    )

    monkeypatch.setattr(
        "best_bird_pipeline.cli.configure_logging",
        Mock(),
    )

    exit_code = main(
        [
            "--config",
            str(tmp_path / "missing.json"),
        ]
    )

    assert exit_code == 1

    mocked_run.assert_not_called()

    assert "GBIF ingestion failed" in caplog.text
