"""Application settings and pipeline configuration."""

import json
from calendar import monthrange
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Technical application settings."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    aws_region: str = "eu-central-1"
    s3_bucket_name: str
    s3_raw_prefix: str = "raw"
    s3_monitoring_prefix: str = "monitoring"
    s3_reference_prefix: str = "reference"

    gbif_username: str | None = None
    gbif_password: SecretStr | None = None
    gbif_email: str | None = None

    gbif_base_url: str = "https://api.gbif.org/v1"

    http_timeout_seconds: int = Field(default=60, gt=0)
    http_max_retries: int = Field(default=5, ge=1)

    gbif_poll_interval_seconds: int = Field(
        default=30,
        gt=0,
    )

    gbif_batch_timeout_seconds: int = Field(
        default=14400,
        gt=0,
    )

    log_level: str = "INFO"

    duckdb_path: Path = PROJECT_ROOT / "data" / "birdwatching.duckdb"

    eea_grid_path: Path = (
        PROJECT_ROOT
        / "data"
        / "reference"
        / "eea"
        / "eea_grid_10km_de_enriched.parquet"
    )

    species_reference_path: Path = (
        PROJECT_ROOT / "data" / "reference" / "gbif" / "species_reference.parquet"
    )

    dataset_reference_path: Path = (
        PROJECT_ROOT / "data" / "reference" / "gbif" / "dataset_reference.parquet"
    )

    @field_validator(
        "duckdb_path",
        "eea_grid_path",
        "species_reference_path",
        "dataset_reference_path",
    )
    @classmethod
    def resolve_path(cls, value: Path) -> Path:
        if not value.is_absolute():
            return (PROJECT_ROOT / value).resolve()

        return value

    open_meteo_base_url: str = "https://archive-api.open-meteo.com/v1"

    open_meteo_model: str = "era5"
    open_meteo_timezone: str = "Europe/Berlin"
    open_meteo_batch_size: int = Field(
        default=20,
        ge=1,
        le=100,
    )
    open_meteo_request_interval_seconds: float = Field(
        default=2.0,
        ge=0,
    )


class Species(BaseModel):
    """Definition of a bird species."""

    scientific_name: str = Field(min_length=1)
    common_name: str = Field(min_length=1)


class SpeciesConfig(BaseModel):
    """Species and geographical extraction filters."""

    country: str = Field(
        default="DE",
        min_length=2,
        max_length=2,
    )

    species: list[Species] = Field(min_length=1)


class MonitoringConfig(BaseModel):
    """Configuration for GBIF availability monitoring."""

    granularity: Literal["daily", "monthly"] = "daily"

    lookback_days: int = Field(
        default=30,
        ge=1,
    )

    history_start: date = date(2025, 1, 1)

    overwrite: bool = False

    @model_validator(mode="after")
    def validate_history_start(self) -> Self:
        """Ensure that history starts at a month boundary."""

        if self.history_start.day != 1:
            raise ValueError("History start must be the first day of a month.")

        return self


class RunConfig(BaseModel):
    """Parameters for a single pipeline run."""

    start_date: date
    end_date: date
    overwrite: bool = False

    @model_validator(mode="after")
    def validate_date_range(self) -> "RunConfig":
        """Ensure that the date range is valid."""

        if self.start_date > self.end_date:
            raise ValueError("start_date must not be after end_date.")

        return self


class WeatherRunConfig(BaseModel):
    """Configuration for a weather ingestion run."""

    start_date: date
    end_date: date
    overwrite: bool = False

    @model_validator(mode="after")
    def validate_date_range(self) -> Self:

        if self.start_date > self.end_date:
            raise ValueError("Start date must not exceed end date.")

        if self.start_date.day != 1:
            raise ValueError("Start date must be the first day of a month.")

        last_day = monthrange(
            self.end_date.year,
            self.end_date.month,
        )[1]

        if self.end_date.day != last_day:
            raise ValueError("End date must be the last day of a month.")

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache application settings."""

    return Settings()


def load_species_config(path: Path) -> SpeciesConfig:
    """Load species configuration from a JSON file."""

    return SpeciesConfig.model_validate_json(path.read_text(encoding="utf-8"))


def load_run_config(path: Path) -> RunConfig:
    """Load pipeline parameters from a JSON file."""

    return RunConfig.model_validate_json(path.read_text(encoding="utf-8"))


def load_monitoring_config(
    path: Path,
) -> MonitoringConfig:
    """Load and validate monitoring configuration."""

    return MonitoringConfig.model_validate_json(path.read_text(encoding="utf-8"))


def load_weather_config(
    path: Path,
) -> WeatherRunConfig:
    """Load weather run configuration from JSON."""

    with path.open(
        "r",
        encoding="utf-8",
    ) as file:
        data = json.load(file)

    return WeatherRunConfig.model_validate(data)
