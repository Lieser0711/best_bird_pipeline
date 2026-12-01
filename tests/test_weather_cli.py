from datetime import date
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from best_bird_pipeline import weather_cli
from best_bird_pipeline.config import WeatherRunConfig
from best_bird_pipeline.pipelines.ingest_weather import (
    WeatherIngestionResult,
)


@pytest.fixture
def config_path(tmp_path):

    path = tmp_path / "weather_config.json"

    path.write_text(
        """
        {
            "start_date": "2025-06-01",
            "end_date": "2025-06-30",
            "overwrite": false
        }
        """,
        encoding="utf-8",
    )

    return path


def test_parse_default_args():

    args = weather_cli.parse_args([])

    assert args.start_date is None
    assert args.end_date is None
    assert args.overwrite is None
    assert args.raw_prefix is None
    assert args.max_grids is None


def test_parse_date_arguments():

    args = weather_cli.parse_args(
        [
            "--start-date",
            "2025-07-01",
            "--end-date",
            "2025-07-31",
        ]
    )

    assert args.start_date == date(2025, 7, 1)
    assert args.end_date == date(2025, 7, 31)


@pytest.mark.parametrize(
    ("flag", "expected"),
    [
        ("--overwrite", True),
        ("--no-overwrite", False),
    ],
)
def test_parse_overwrite(flag, expected):

    args = weather_cli.parse_args([flag])

    assert args.overwrite is expected


def test_parse_max_grids():

    args = weather_cli.parse_args(
        [
            "--max-grids",
            "5",
        ]
    )

    assert args.max_grids == 5


@pytest.mark.parametrize("value", ["0", "-1"])
def test_invalid_max_grids(value):

    with pytest.raises(SystemExit) as exc:
        weather_cli.parse_args(
            [
                "--max-grids",
                value,
            ]
        )

    assert exc.value.code == 2


def test_invalid_date_argument():

    with pytest.raises(SystemExit) as exc:
        weather_cli.parse_args(
            [
                "--start-date",
                "invalid",
            ]
        )

    assert exc.value.code == 2


def test_resolve_json_config(config_path):

    args = weather_cli.parse_args(
        [
            "--config",
            str(config_path),
        ]
    )

    config = weather_cli.resolve_run_config(args)

    assert config.start_date == date(2025, 6, 1)
    assert config.end_date == date(2025, 6, 30)
    assert config.overwrite is False


def test_cli_overrides_json(config_path):

    args = weather_cli.parse_args(
        [
            "--config",
            str(config_path),
            "--start-date",
            "2025-07-01",
            "--end-date",
            "2025-07-31",
            "--overwrite",
        ]
    )

    config = weather_cli.resolve_run_config(args)

    assert config.start_date == date(2025, 7, 1)
    assert config.end_date == date(2025, 7, 31)
    assert config.overwrite is True


def test_invalid_config_after_override(config_path):

    args = weather_cli.parse_args(
        [
            "--config",
            str(config_path),
            "--start-date",
            "2025-07-01",
        ]
    )

    with pytest.raises(ValidationError):
        weather_cli.resolve_run_config(args)


def test_main_success(
    config_path,
    monkeypatch,
):

    mock_run = Mock(
        return_value=WeatherIngestionResult(
            requested_months=1,
            processed_grid_months=5,
            weather_rows_written=150,
        )
    )

    monkeypatch.setattr(
        weather_cli,
        "run_pipeline",
        mock_run,
    )

    monkeypatch.setattr(
        weather_cli,
        "configure_logging",
        Mock(),
    )

    exit_code = weather_cli.main(
        [
            "--config",
            str(config_path),
            "--raw-prefix",
            "sandbox/weather_test",
            "--max-grids",
            "5",
        ]
    )

    assert exit_code == 0

    mock_run.assert_called_once_with(
        run_config=WeatherRunConfig(
            start_date=date(2025, 6, 1),
            end_date=date(2025, 6, 30),
            overwrite=False,
        ),
        raw_prefix="sandbox/weather_test",
        max_grids=5,
    )


def test_main_pipeline_failure(
    config_path,
    monkeypatch,
):

    mock_run = Mock(side_effect=RuntimeError("Simulated pipeline failure."))

    monkeypatch.setattr(
        weather_cli,
        "run_pipeline",
        mock_run,
    )

    monkeypatch.setattr(
        weather_cli,
        "configure_logging",
        Mock(),
    )

    exit_code = weather_cli.main(
        [
            "--config",
            str(config_path),
        ]
    )

    assert exit_code == 1


def test_limited_run_requires_sandbox(
    monkeypatch,
):

    monkeypatch.setattr(
        weather_cli,
        "get_settings",
        Mock(),
    )

    config = WeatherRunConfig(
        start_date=date(2025, 6, 1),
        end_date=date(2025, 6, 30),
    )

    with pytest.raises(
        ValueError,
        match="sandbox prefix",
    ):
        weather_cli.run_pipeline(
            run_config=config,
            raw_prefix="raw",
            max_grids=5,
        )
