"""Application settings and pipeline configuration."""

from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)


class Settings(BaseSettings):
    """Technical application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    aws_region: str = "eu-central-1"
    s3_bucket_name: str
    s3_raw_prefix: str = "raw"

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
