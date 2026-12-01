"""Extract daily observations using the Open-Meteo API."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import pandas as pd

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.open_meteo_client import (
    OpenMeteoClient,
)

logger = logging.getLogger(__name__)


ARCHIVE_ENDPOINT = "archive"

WEATHER_VARIABLES = (
    "temperature_2m_mean",
    "precipitation_sum",
    "wind_speed_10m_max",
)

EXPECTED_UNITS = {
    "time": "iso8601",
    "temperature_2m_mean": "°C",
    "precipitation_sum": "mm",
    "wind_speed_10m_max": "km/h",
}


class OpenMeteoResponseError(RuntimeError):
    """Raised when an API response is invalid."""


@dataclass(frozen=True)
class WeatherLocation:
    """Spatial location for weather extraction."""

    grid_id: str
    latitude: float
    longitude: float


class OpenMeteoAPI:
    """Extract historical daily weather observations."""

    def __init__(
        self,
        client: OpenMeteoClient,
        settings: Settings,
    ) -> None:

        self.client = client

        self.model = settings.open_meteo_model

        self.timezone = settings.open_meteo_timezone

        self.batch_size = settings.open_meteo_batch_size

    def validate_locations(
        self,
        locations: list[WeatherLocation],
    ) -> None:
        """Validate requested spatial locations."""

        if not locations:
            raise ValueError("At least one location is required.")

        if len(locations) > self.batch_size:
            raise ValueError("Number of locations exceeds batch size.")

        grid_ids = [location.grid_id for location in locations]

        if len(grid_ids) != len(set(grid_ids)):
            raise ValueError("Duplicate grid IDs are not allowed.")

        for location in locations:
            if not location.grid_id.strip():
                raise ValueError("Grid ID must not be empty.")

            if not (-90 <= location.latitude <= 90):
                raise ValueError(f"Invalid latitude: {location.latitude}")

            if not (-180 <= location.longitude <= 180):
                raise ValueError(f"Invalid longitude: {location.longitude}")

    def build_params(
        self,
        locations: list[WeatherLocation],
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """Build historical weather request parameters."""

        if start_date > end_date:
            raise ValueError("Start date must not exceed end date.")

        self.validate_locations(locations)

        return {
            "latitude": ",".join(str(location.latitude) for location in locations),
            "longitude": ",".join(str(location.longitude) for location in locations),
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "daily": ",".join(WEATHER_VARIABLES),
            "timezone": self.timezone,
            "models": self.model,
            "temperature_unit": "celsius",
            "precipitation_unit": "mm",
            "wind_speed_unit": "kmh",
        }

    @staticmethod
    def validate_units(
        response: dict[str, Any],
    ) -> None:
        """Validate returned weather measurement units."""

        units = response.get("daily_units")

        if not isinstance(units, dict):
            raise OpenMeteoResponseError("Missing daily units.")

        for variable, expected_unit in EXPECTED_UNITS.items():
            actual_unit = units.get(variable)

            if actual_unit != expected_unit:
                raise OpenMeteoResponseError(
                    f"Unexpected unit for {variable}: "
                    f"{actual_unit!r}; "
                    f"expected {expected_unit!r}."
                )

    @staticmethod
    def validate_dates(
        dataframe: pd.DataFrame,
        start_date: date,
        end_date: date,
    ) -> None:
        """Validate complete daily date coverage."""

        expected_dates = set(
            pd.date_range(
                start_date,
                end_date,
                freq="D",
            ).date
        )

        actual_dates = set(dataframe["weather_date"])

        if dataframe["weather_date"].duplicated().any():
            raise OpenMeteoResponseError("Duplicate weather dates.")

        if actual_dates != expected_dates:
            missing_dates = expected_dates - actual_dates

            unexpected_dates = actual_dates - expected_dates

            raise OpenMeteoResponseError(
                "Unexpected date coverage. "
                f"Missing: {sorted(missing_dates)}; "
                f"Unexpected: {sorted(unexpected_dates)}."
            )

    @staticmethod
    def calculate_distance_km(
        latitude_1: float,
        longitude_1: float,
        latitude_2: float,
        longitude_2: float,
    ) -> float:
        """Calculate great-circle distance in kilometers."""

        earth_radius_km = 6371.0

        lat_1 = math.radians(latitude_1)
        lat_2 = math.radians(latitude_2)

        delta_lat = math.radians(latitude_2 - latitude_1)

        delta_lon = math.radians(longitude_2 - longitude_1)

        a = (
            math.sin(delta_lat / 2) ** 2
            + math.cos(lat_1) * math.cos(lat_2) * math.sin(delta_lon / 2) ** 2
        )

        a = min(1.0, max(0.0, a))

        return 2 * earth_radius_km * math.asin(math.sqrt(a))

    def validate_location_response(
        self,
        response: dict[str, Any],
        location: WeatherLocation,
    ) -> None:
        """Check returned coordinates and timezone."""

        try:
            latitude = float(response["latitude"])
            longitude = float(response["longitude"])

        except (KeyError, TypeError, ValueError) as exc:
            raise OpenMeteoResponseError(
                "Missing or invalid response coordinates."
            ) from exc

        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise OpenMeteoResponseError("Response coordinates are out of range.")

        distance_km = self.calculate_distance_km(
            location.latitude,
            location.longitude,
            latitude,
            longitude,
        )

        if distance_km > 50:
            raise OpenMeteoResponseError(
                f"Unexpected response location for "
                f"{location.grid_id}: "
                f"{distance_km:.2f} km from request."
            )

        if response.get("timezone") != self.timezone:
            raise OpenMeteoResponseError("Unexpected response timezone.")

    def parse_response(
        self,
        response: dict[str, Any],
        location: WeatherLocation,
        start_date: date,
        end_date: date,
        extracted_at: datetime,
    ) -> pd.DataFrame:
        """Convert one location response into daily rows."""

        if response.get("error"):
            raise OpenMeteoResponseError(
                response.get(
                    "reason",
                    "Unknown Open-Meteo error.",
                )
            )

        self.validate_units(response)

        self.validate_location_response(
            response,
            location,
        )

        daily = response.get("daily")

        if not isinstance(daily, dict):
            raise OpenMeteoResponseError("Missing daily weather data.")

        required_columns = {
            "time",
            *WEATHER_VARIABLES,
        }

        missing_columns = required_columns - daily.keys()

        if missing_columns:
            raise OpenMeteoResponseError(
                f"Missing daily variables: {sorted(missing_columns)}."
            )

        try:
            dataframe = pd.DataFrame(
                {
                    column: daily[column]
                    for column in (
                        "time",
                        *WEATHER_VARIABLES,
                    )
                }
            )

            dataframe = dataframe.rename(columns={"time": "weather_date"})

            dataframe["weather_date"] = pd.to_datetime(
                dataframe["weather_date"],
                format="%Y-%m-%d",
                errors="raise",
            ).dt.date

        except (ValueError, TypeError) as exc:
            raise OpenMeteoResponseError("Invalid daily weather data.") from exc

        self.validate_dates(
            dataframe,
            start_date,
            end_date,
        )

        dataframe["grid_id"] = location.grid_id

        dataframe["requested_latitude"] = location.latitude

        dataframe["requested_longitude"] = location.longitude

        dataframe["latitude"] = response["latitude"]

        dataframe["longitude"] = response["longitude"]

        dataframe["elevation"] = response.get("elevation")

        dataframe["weather_model"] = self.model

        dataframe["timezone"] = self.timezone

        dataframe["extraction_source"] = "open_meteo_archive"

        dataframe["extracted_at"] = extracted_at

        return dataframe

    def fetch_daily_weather(
        self,
        locations: list[WeatherLocation],
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        """Retrieve daily weather for a batch of locations."""

        params = self.build_params(
            locations,
            start_date,
            end_date,
        )

        logger.info(
            "Requesting weather for %s locations from %s to %s",
            len(locations),
            start_date,
            end_date,
        )

        response = self.client.get_json(
            ARCHIVE_ENDPOINT,
            params=params,
        )

        if isinstance(response, dict):
            responses = [response]

        elif isinstance(response, list):
            responses = response

        else:
            raise OpenMeteoResponseError("Unexpected API response type.")

        if len(responses) != len(locations):
            raise OpenMeteoResponseError(
                "Response count does not match requested location count."
            )

        extracted_at = datetime.now(UTC)

        frames = []

        for location, result in zip(
            locations,
            responses,
            strict=True,
        ):
            if not isinstance(result, dict):
                raise OpenMeteoResponseError("Invalid location response.")

            frame = self.parse_response(
                response=result,
                location=location,
                start_date=start_date,
                end_date=end_date,
                extracted_at=extracted_at,
            )

            frames.append(frame)

        dataframe = pd.concat(
            frames,
            ignore_index=True,
        )

        expected_rows = len(locations) * ((end_date - start_date).days + 1)

        if len(dataframe) != expected_rows:
            raise OpenMeteoResponseError(
                f"Expected {expected_rows} rows, received {len(dataframe)}."
            )

        if dataframe.duplicated(subset=["grid_id", "weather_date"]).any():
            raise OpenMeteoResponseError("Duplicate grid-date combinations.")

        logger.info(
            "Received %s weather records",
            len(dataframe),
        )

        return dataframe
