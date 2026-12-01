"""Unit tests for the GBIF availability monitoring command-line interface."""

import json
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from pydantic import ValidationError

from best_bird_pipeline import monitoring_cli
from best_bird_pipeline.config import MonitoringConfig
from best_bird_pipeline.pipelines.monitor_availability import (
    MonitoringResult,
)


@pytest.fixture
def monitoring_config_path(tmp_path):
    """Create a temporary monitoring configuration file."""

    path = tmp_path / "monitoring_config.json"

    path.write_text(
        json.dumps(
            {
                "granularity": "daily",
                "lookback_days": 30,
                "history_start": "2025-01-01",
                "overwrite": False,
            }
        ),
        encoding="utf-8",
    )

    return path


@pytest.fixture
def species_config():
    """Create a simulated species configuration."""

    return Mock(
        country="DE",
        species=[
            Mock(scientific_name="Turdus merula"),
            Mock(scientific_name="Parus major"),
        ],
    )


@pytest.fixture
def monitoring_result():
    """Create a successful monitoring result."""

    return MonitoringResult(
        snapshot_date=date(2026, 12, 1),
        granularity="daily",
        config_hash="test-config-hash",
        planned_periods=3,
        collected_periods=3,
        dataset_rows=5,
        unique_datasets=2,
        total_observations=350,
        empty_periods=1,
        skipped=False,
        counts_key="monitoring/counts.parquet",
        periods_key="monitoring/periods.parquet",
        metadata_key="monitoring/metadata.json",
    )


def test_parse_args_defaults():
    args = monitoring_cli.parse_args([])

    assert args.config == Path("config/monitoring_config.json")

    assert args.species_config == Path("config/species.json")

    assert args.granularity is None
    assert args.lookback_days is None
    assert args.history_start is None
    assert args.overwrite is None
    assert args.monitoring_prefix is None


def test_parse_args_custom_values():
    args = monitoring_cli.parse_args(
        [
            "--config",
            "custom/monitoring.json",
            "--species-config",
            "custom/species.json",
            "--granularity",
            "monthly",
            "--lookback-days",
            "14",
            "--history-start",
            "2015-01-01",
            "--overwrite",
            "--monitoring-prefix",
            "sandbox/monitoring",
        ]
    )

    assert args.config == Path("custom/monitoring.json")

    assert args.species_config == Path("custom/species.json")

    assert args.granularity == "monthly"
    assert args.lookback_days == 14
    assert args.history_start == date(2015, 1, 1)
    assert args.overwrite is True

    assert args.monitoring_prefix == ("sandbox/monitoring")


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ([], None),
        (["--overwrite"], True),
        (["--no-overwrite"], False),
    ],
)
def test_parse_args_overwrite(arguments, expected):
    args = monitoring_cli.parse_args(arguments)

    assert args.overwrite is expected


@pytest.mark.parametrize(
    "arguments",
    [
        ["--granularity", "weekly"],
        ["--lookback-days", "abc"],
        ["--history-start", "invalid-date"],
        ["--unknown-argument"],
        ["--lookback-days"],
    ],
)
def test_parse_args_invalid_arguments(arguments):
    with pytest.raises(SystemExit) as exc_info:
        monitoring_cli.parse_args(arguments)

    assert exc_info.value.code == 2


def test_parse_args_help(capsys):
    with pytest.raises(SystemExit) as exc_info:
        monitoring_cli.parse_args(["--help"])

    assert exc_info.value.code == 0

    captured = capsys.readouterr()

    assert "--granularity" in captured.out
    assert "--lookback-days" in captured.out
    assert "--history-start" in captured.out
    assert "--monitoring-prefix" in captured.out


def test_resolve_monitoring_config_from_file(
    monitoring_config_path,
):
    args = monitoring_cli.parse_args(
        [
            "--config",
            str(monitoring_config_path),
        ]
    )

    config = monitoring_cli.resolve_monitoring_config(args)

    assert isinstance(config, MonitoringConfig)
    assert config.granularity == "daily"
    assert config.lookback_days == 30
    assert config.history_start == date(2025, 1, 1)
    assert config.overwrite is False


def test_resolve_monitoring_config_with_overrides(
    monitoring_config_path,
):
    args = monitoring_cli.parse_args(
        [
            "--config",
            str(monitoring_config_path),
            "--granularity",
            "monthly",
            "--lookback-days",
            "14",
            "--history-start",
            "2015-01-01",
            "--overwrite",
        ]
    )

    config = monitoring_cli.resolve_monitoring_config(args)

    assert config.granularity == "monthly"
    assert config.lookback_days == 14
    assert config.history_start == date(2015, 1, 1)
    assert config.overwrite is True


def test_resolve_monitoring_config_partial_override(
    monitoring_config_path,
):
    args = monitoring_cli.parse_args(
        [
            "--config",
            str(monitoring_config_path),
            "--lookback-days",
            "7",
        ]
    )

    config = monitoring_cli.resolve_monitoring_config(args)

    assert config.granularity == "daily"
    assert config.lookback_days == 7
    assert config.history_start == date(2025, 1, 1)
    assert config.overwrite is False


def test_resolve_monitoring_config_no_overwrite(
    monitoring_config_path,
):
    monitoring_config_path.write_text(
        json.dumps({"overwrite": True}),
        encoding="utf-8",
    )

    args = monitoring_cli.parse_args(
        [
            "--config",
            str(monitoring_config_path),
            "--no-overwrite",
        ]
    )

    config = monitoring_cli.resolve_monitoring_config(args)

    assert config.overwrite is False


def test_resolve_monitoring_config_preserves_overwrite(
    monitoring_config_path,
):
    monitoring_config_path.write_text(
        json.dumps({"overwrite": True}),
        encoding="utf-8",
    )

    args = monitoring_cli.parse_args(
        [
            "--config",
            str(monitoring_config_path),
        ]
    )

    config = monitoring_cli.resolve_monitoring_config(args)

    assert config.overwrite is True


@pytest.mark.parametrize(
    "arguments",
    [
        ["--lookback-days", "0"],
        ["--lookback-days", "-5"],
        ["--history-start", "2025-01-15"],
    ],
)
def test_resolve_monitoring_config_invalid_override(
    monitoring_config_path,
    arguments,
):
    args = monitoring_cli.parse_args(
        [
            "--config",
            str(monitoring_config_path),
            *arguments,
        ]
    )

    with pytest.raises(ValidationError):
        monitoring_cli.resolve_monitoring_config(args)


def test_resolve_monitoring_config_missing_file(
    tmp_path,
):
    args = monitoring_cli.parse_args(
        [
            "--config",
            str(tmp_path / "missing.json"),
        ]
    )

    with pytest.raises(FileNotFoundError):
        monitoring_cli.resolve_monitoring_config(args)


@pytest.fixture
def mocked_dependencies(monitoring_result):
    """Mock all external monitoring dependencies."""

    settings = Mock(
        s3_bucket_name="test-bucket",
        aws_region="eu-central-1",
        s3_monitoring_prefix="monitoring",
    )

    with (
        patch.object(
            monitoring_cli,
            "get_settings",
            return_value=settings,
        ) as settings_mock,
        patch.object(
            monitoring_cli,
            "S3Storage",
        ) as storage_mock,
        patch.object(
            monitoring_cli,
            "GBIFClient",
        ) as client_mock,
        patch.object(
            monitoring_cli,
            "GBIFSearchAPI",
        ) as search_mock,
        patch.object(
            monitoring_cli,
            "GBIFAvailabilityAPI",
        ) as availability_mock,
        patch.object(
            monitoring_cli,
            "GBIFAvailabilityPipeline",
        ) as pipeline_mock,
    ):
        pipeline_mock.return_value.run.return_value = monitoring_result

        yield {
            "settings": settings,
            "get_settings": settings_mock,
            "storage": storage_mock,
            "client": client_mock,
            "search": search_mock,
            "availability": availability_mock,
            "pipeline": pipeline_mock,
        }


def test_run_pipeline_success(
    mocked_dependencies,
    species_config,
    monitoring_result,
):
    config = MonitoringConfig(
        granularity="daily",
        lookback_days=3,
    )

    result = monitoring_cli.run_pipeline(
        monitoring_config=config,
        species_config=species_config,
    )

    assert result is monitoring_result

    mocked_dependencies["get_settings"].assert_called_once_with()

    mocked_dependencies["storage"].assert_called_once_with(
        bucket_name="test-bucket",
        region_name="eu-central-1",
    )

    mocked_dependencies["client"].assert_called_once_with(
        mocked_dependencies["settings"]
    )

    client = mocked_dependencies["client"].return_value.__enter__.return_value

    mocked_dependencies["search"].assert_called_once_with(client)

    mocked_dependencies["availability"].assert_called_once_with(client)

    mocked_dependencies["pipeline"].assert_called_once_with(
        search_api=(mocked_dependencies["search"].return_value),
        availability_api=(mocked_dependencies["availability"].return_value),
        storage=(mocked_dependencies["storage"].return_value),
        monitoring_prefix="monitoring",
    )

    mocked_dependencies["pipeline"].return_value.run.assert_called_once_with(
        scientific_names=[
            "Turdus merula",
            "Parus major",
        ],
        granularity="daily",
        lookback_days=3,
        history_start=date(2025, 1, 1),
        overwrite=False,
    )


def test_run_pipeline_monthly(
    mocked_dependencies,
    species_config,
):
    config = MonitoringConfig(
        granularity="monthly",
        history_start=date(2015, 1, 1),
        overwrite=True,
    )

    monitoring_cli.run_pipeline(
        monitoring_config=config,
        species_config=species_config,
    )

    mocked_dependencies["pipeline"].return_value.run.assert_called_once_with(
        scientific_names=[
            "Turdus merula",
            "Parus major",
        ],
        granularity="monthly",
        lookback_days=30,
        history_start=date(2015, 1, 1),
        overwrite=True,
    )


@pytest.mark.parametrize(
    ("prefix", "expected"),
    [
        (None, "monitoring"),
        ("sandbox/test", "sandbox/test"),
        ("/sandbox/test/", "sandbox/test"),
        ("  sandbox/test  ", "sandbox/test"),
    ],
)
def test_run_pipeline_monitoring_prefix(
    mocked_dependencies,
    species_config,
    prefix,
    expected,
):
    monitoring_cli.run_pipeline(
        monitoring_config=MonitoringConfig(),
        species_config=species_config,
        monitoring_prefix=prefix,
    )

    pipeline_kwargs = mocked_dependencies["pipeline"].call_args.kwargs

    assert pipeline_kwargs["monitoring_prefix"] == expected


@pytest.mark.parametrize(
    "prefix",
    ["", " ", "/", "///", " / "],
)
def test_run_pipeline_rejects_empty_prefix(
    mocked_dependencies,
    species_config,
    prefix,
):
    with pytest.raises(
        ValueError,
        match="Monitoring prefix must not be empty",
    ):
        monitoring_cli.run_pipeline(
            monitoring_config=MonitoringConfig(),
            species_config=species_config,
            monitoring_prefix=prefix,
        )

    mocked_dependencies["storage"].assert_not_called()

    mocked_dependencies["client"].assert_not_called()


def test_run_pipeline_rejects_unsupported_country(
    mocked_dependencies,
    species_config,
):
    species_config.country = "FR"

    with pytest.raises(
        ValueError,
        match="Only Germany is currently supported",
    ):
        monitoring_cli.run_pipeline(
            monitoring_config=MonitoringConfig(),
            species_config=species_config,
        )

    mocked_dependencies["get_settings"].assert_not_called()

    mocked_dependencies["storage"].assert_not_called()


def test_run_pipeline_exits_client_context(
    mocked_dependencies,
    species_config,
):
    monitoring_cli.run_pipeline(
        monitoring_config=MonitoringConfig(),
        species_config=species_config,
    )

    context_manager = mocked_dependencies["client"].return_value

    context_manager.__enter__.assert_called_once_with()

    context_manager.__exit__.assert_called_once_with(
        None,
        None,
        None,
    )


def test_run_pipeline_exits_client_context_on_failure(
    mocked_dependencies,
    species_config,
):
    error = RuntimeError("Monitoring failed")

    mocked_dependencies["pipeline"].return_value.run.side_effect = error

    with pytest.raises(
        RuntimeError,
        match="Monitoring failed",
    ):
        monitoring_cli.run_pipeline(
            monitoring_config=MonitoringConfig(),
            species_config=species_config,
        )

    context_manager = mocked_dependencies["client"].return_value

    context_manager.__exit__.assert_called_once()

    exception_type, exception, traceback = context_manager.__exit__.call_args.args

    assert exception_type is RuntimeError
    assert exception is error
    assert traceback is not None


@pytest.fixture
def mocked_main(species_config, monitoring_result):
    """Mock dependencies used by the CLI entry point."""

    config = MonitoringConfig(
        granularity="daily",
        lookback_days=3,
    )

    with (
        patch.object(
            monitoring_cli,
            "configure_logging",
        ) as logging_mock,
        patch.object(
            monitoring_cli,
            "resolve_monitoring_config",
            return_value=config,
        ) as config_mock,
        patch.object(
            monitoring_cli,
            "load_species_config",
            return_value=species_config,
        ) as species_mock,
        patch.object(
            monitoring_cli,
            "run_pipeline",
            return_value=monitoring_result,
        ) as pipeline_mock,
    ):
        yield {
            "config": config,
            "logging": logging_mock,
            "resolve_config": config_mock,
            "load_species": species_mock,
            "run_pipeline": pipeline_mock,
        }


def test_main_success(
    mocked_main,
    species_config,
):
    exit_code = monitoring_cli.main(
        [
            "--granularity",
            "daily",
            "--lookback-days",
            "3",
            "--monitoring-prefix",
            "sandbox/test",
        ]
    )

    assert exit_code == 0

    mocked_main["logging"].assert_called_once_with()

    mocked_main["resolve_config"].assert_called_once()

    mocked_main["load_species"].assert_called_once_with(Path("config/species.json"))

    mocked_main["run_pipeline"].assert_called_once_with(
        monitoring_config=mocked_main["config"],
        species_config=species_config,
        monitoring_prefix="sandbox/test",
    )


def test_main_skipped_snapshot(
    mocked_main,
    monitoring_result,
):
    monitoring_result.skipped = True

    exit_code = monitoring_cli.main([])

    assert exit_code == 0


def test_main_handles_configuration_error(
    mocked_main,
    caplog,
):
    mocked_main["resolve_config"].side_effect = ValueError("Invalid configuration")

    exit_code = monitoring_cli.main([])

    assert exit_code == 1

    mocked_main["load_species"].assert_not_called()

    mocked_main["run_pipeline"].assert_not_called()

    assert "Invalid configuration" in caplog.text


def test_main_handles_species_config_error(
    mocked_main,
    caplog,
):
    mocked_main["load_species"].side_effect = FileNotFoundError(
        "Species configuration missing"
    )

    exit_code = monitoring_cli.main([])

    assert exit_code == 1

    mocked_main["run_pipeline"].assert_not_called()

    assert "Species configuration missing" in caplog.text


def test_main_handles_pipeline_failure(
    mocked_main,
    caplog,
):
    mocked_main["run_pipeline"].side_effect = RuntimeError("GBIF API unavailable")

    exit_code = monitoring_cli.main([])

    assert exit_code == 1

    assert "GBIF availability monitoring failed" in caplog.text

    assert "GBIF API unavailable" in caplog.text


def test_main_logs_successful_result(
    mocked_main,
    caplog,
):
    with caplog.at_level("INFO"):
        exit_code = monitoring_cli.main([])

    assert exit_code == 0

    assert "Starting GBIF availability monitoring" in caplog.text

    assert "Monitoring result" in caplog.text
    assert "total_observations" in caplog.text


def test_main_invalid_arguments(mocked_main):
    with pytest.raises(SystemExit) as exc_info:
        monitoring_cli.main(["--granularity", "weekly"])

    assert exc_info.value.code == 2

    mocked_main["logging"].assert_not_called()

    mocked_main["run_pipeline"].assert_not_called()
