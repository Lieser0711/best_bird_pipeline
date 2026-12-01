"""Unit tests for configuration models and configuration loading."""

import json
from datetime import date

import pytest
from pydantic import ValidationError

from best_bird_pipeline.config import (
    MonitoringConfig,
    WeatherRunConfig,
    load_monitoring_config,
    load_weather_config,
)


def test_monitoring_config_defaults():
    config = MonitoringConfig()

    assert config.granularity == "daily"
    assert config.lookback_days == 30
    assert config.history_start == date(2025, 1, 1)
    assert config.overwrite is False


def test_monitoring_config_custom_values():
    config = MonitoringConfig(
        granularity="monthly",
        lookback_days=60,
        history_start=date(2015, 1, 1),
        overwrite=True,
    )

    assert config.granularity == "monthly"
    assert config.lookback_days == 60
    assert config.history_start == date(2015, 1, 1)
    assert config.overwrite is True


def test_monitoring_config_invalid_granularity():
    with pytest.raises(ValidationError):
        MonitoringConfig.model_validate({"granularity": "weekly"})


@pytest.mark.parametrize("lookback_days", [0, -1, -30])
def test_monitoring_config_invalid_lookback(
    lookback_days,
):
    with pytest.raises(ValidationError):
        MonitoringConfig(lookback_days=lookback_days)


def test_monitoring_config_invalid_history_start():
    with pytest.raises(
        ValidationError,
        match="History start must be the first day",
    ):
        MonitoringConfig(history_start=date(2025, 1, 15))


def test_load_monitoring_config(tmp_path):
    path = tmp_path / "monitoring_config.json"

    path.write_text(
        json.dumps(
            {
                "granularity": "monthly",
                "lookback_days": 14,
                "history_start": "2015-01-01",
                "overwrite": True,
            }
        ),
        encoding="utf-8",
    )

    config = load_monitoring_config(path)

    assert config.granularity == "monthly"
    assert config.lookback_days == 14
    assert config.history_start == date(2015, 1, 1)
    assert config.overwrite is True


def test_load_monitoring_config_missing_file(tmp_path):
    path = tmp_path / "missing.json"

    with pytest.raises(FileNotFoundError):
        load_monitoring_config(path)


def test_load_monitoring_config_invalid_json(tmp_path):
    path = tmp_path / "monitoring_config.json"

    path.write_text(
        "invalid json",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_monitoring_config(path)


def test_valid_weather_config():

    config = WeatherRunConfig(
        start_date=date(2025, 6, 1),
        end_date=date(2025, 6, 30),
    )

    assert config.overwrite is False


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [
        ("2025-06-30", "2025-06-01"),
        ("2025-06-15", "2025-06-30"),
        ("2025-06-01", "2025-06-15"),
        ("2024-02-01", "2024-02-28"),
    ],
)
def test_invalid_weather_config(
    start_date,
    end_date,
):

    with pytest.raises(ValidationError):
        WeatherRunConfig(
            start_date=start_date,
            end_date=end_date,
        )


def test_weather_config_leap_year():

    config = WeatherRunConfig(
        start_date=date(2024, 2, 1),
        end_date=date(2024, 2, 29),
    )

    assert config.end_date.day == 29


def test_load_weather_config(tmp_path):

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

    config = load_weather_config(path)

    assert config.start_date == date(2025, 6, 1)
    assert config.end_date == date(2025, 6, 30)
    assert config.overwrite is False
