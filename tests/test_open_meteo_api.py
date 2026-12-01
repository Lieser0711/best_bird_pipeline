from datetime import date
from unittest.mock import Mock

import pandas as pd
import pytest

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.open_meteo_api import (
    OpenMeteoAPI,
    OpenMeteoResponseError,
    WeatherLocation,
)
from best_bird_pipeline.extract.open_meteo_client import (
    OpenMeteoClient,
)

START_DATE = date(2025, 6, 1)
END_DATE = date(2025, 6, 3)


@pytest.fixture
def settings():

    return Settings(
        _env_file=None,
        s3_bucket_name="test-bucket",
        open_meteo_model="era5",
        open_meteo_timezone="Europe/Berlin",
        open_meteo_batch_size=20,
    )


@pytest.fixture
def client():

    return Mock(spec=OpenMeteoClient)


@pytest.fixture
def api(client, settings):

    return OpenMeteoAPI(
        client=client,
        settings=settings,
    )


@pytest.fixture
def location():

    return WeatherLocation(
        grid_id="Grid_A",
        latitude=53.55,
        longitude=10.00,
    )


def make_response(
    latitude=53.55,
    longitude=10.00,
):

    return {
        "latitude": latitude,
        "longitude": longitude,
        "elevation": 15.0,
        "timezone": "Europe/Berlin",
        "daily_units": {
            "time": "iso8601",
            "temperature_2m_mean": "°C",
            "precipitation_sum": "mm",
            "wind_speed_10m_max": "km/h",
        },
        "daily": {
            "time": [
                "2025-06-01",
                "2025-06-02",
                "2025-06-03",
            ],
            "temperature_2m_mean": [
                18.5,
                20.0,
                19.2,
            ],
            "precipitation_sum": [
                0.0,
                2.5,
                0.1,
            ],
            "wind_speed_10m_max": [
                15.0,
                21.0,
                18.0,
            ],
        },
    }


def test_build_params(api, location):

    params = api.build_params(
        [location],
        START_DATE,
        END_DATE,
    )

    assert params["latitude"] == "53.55"

    assert params["longitude"] == "10.0"

    assert params["start_date"] == "2025-06-01"

    assert params["end_date"] == "2025-06-03"

    assert params["models"] == "era5"

    assert params["timezone"] == "Europe/Berlin"

    assert params["daily"] == (
        "temperature_2m_mean,precipitation_sum,wind_speed_10m_max"
    )


def test_build_params_multiple_locations(
    api,
    location,
):

    second_location = WeatherLocation(
        grid_id="Grid_B",
        latitude=52.52,
        longitude=13.40,
    )

    params = api.build_params(
        [location, second_location],
        START_DATE,
        END_DATE,
    )

    assert params["latitude"] == "53.55,52.52"

    assert params["longitude"] == "10.0,13.4"


def test_invalid_date_range(api, location):

    with pytest.raises(ValueError):
        api.build_params(
            [location],
            END_DATE,
            START_DATE,
        )


def test_empty_locations(api):

    with pytest.raises(ValueError):
        api.build_params(
            [],
            START_DATE,
            END_DATE,
        )


def test_duplicate_grid_ids(api, location):

    with pytest.raises(ValueError):
        api.build_params(
            [location, location],
            START_DATE,
            END_DATE,
        )


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (91, 10),
        (-91, 10),
        (53, 181),
        (53, -181),
        (float("nan"), 10),
        (53, float("inf")),
    ],
)
def test_invalid_coordinates(
    api,
    latitude,
    longitude,
):

    location = WeatherLocation(
        grid_id="Grid_A",
        latitude=latitude,
        longitude=longitude,
    )

    with pytest.raises(ValueError):
        api.build_params(
            [location],
            START_DATE,
            END_DATE,
        )


def test_batch_size_exceeded(api):

    locations = [
        WeatherLocation(
            grid_id=f"Grid_{i}",
            latitude=53.55,
            longitude=10.00,
        )
        for i in range(21)
    ]

    with pytest.raises(ValueError):
        api.build_params(
            locations,
            START_DATE,
            END_DATE,
        )


def test_fetch_single_location(
    api,
    client,
    location,
):

    client.get_json.return_value = make_response()

    result = api.fetch_daily_weather(
        [location],
        START_DATE,
        END_DATE,
    )

    assert len(result) == 3

    assert result["grid_id"].unique().tolist() == ["Grid_A"]

    assert result["weather_date"].tolist() == [
        date(2025, 6, 1),
        date(2025, 6, 2),
        date(2025, 6, 3),
    ]

    assert result["temperature_2m_mean"].tolist() == [
        18.5,
        20.0,
        19.2,
    ]

    assert result["weather_model"].eq("era5").all()

    assert result["extracted_at"].notna().all()

    client.get_json.assert_called_once()


def test_fetch_multiple_locations(
    api,
    client,
    location,
):

    second_location = WeatherLocation(
        grid_id="Grid_B",
        latitude=52.52,
        longitude=13.40,
    )

    client.get_json.return_value = [
        make_response(),
        make_response(
            latitude=52.52,
            longitude=13.40,
        ),
    ]

    result = api.fetch_daily_weather(
        [location, second_location],
        START_DATE,
        END_DATE,
    )

    assert len(result) == 6

    assert result["grid_id"].nunique() == 2

    assert not result.duplicated(subset=["grid_id", "weather_date"]).any()

    assert (result.groupby("grid_id").size() == 3).all()


def test_missing_weather_values_are_preserved(
    api,
    client,
    location,
):

    response = make_response()

    response["daily"]["temperature_2m_mean"][0] = None

    client.get_json.return_value = response

    result = api.fetch_daily_weather(
        [location],
        START_DATE,
        END_DATE,
    )

    assert pd.isna(result["temperature_2m_mean"].iloc[0])


def test_missing_daily_data(
    api,
    client,
    location,
):

    response = make_response()

    del response["daily"]

    client.get_json.return_value = response

    with pytest.raises(OpenMeteoResponseError):
        api.fetch_daily_weather(
            [location],
            START_DATE,
            END_DATE,
        )


def test_missing_weather_variable(
    api,
    client,
    location,
):

    response = make_response()

    del response["daily"]["precipitation_sum"]

    client.get_json.return_value = response

    with pytest.raises(OpenMeteoResponseError):
        api.fetch_daily_weather(
            [location],
            START_DATE,
            END_DATE,
        )


def test_unexpected_unit(
    api,
    client,
    location,
):

    response = make_response()

    response["daily_units"]["wind_speed_10m_max"] = "m/s"

    client.get_json.return_value = response

    with pytest.raises(
        OpenMeteoResponseError,
        match="Unexpected unit",
    ):
        api.fetch_daily_weather(
            [location],
            START_DATE,
            END_DATE,
        )


def test_duplicate_dates(
    api,
    client,
    location,
):

    response = make_response()

    response["daily"]["time"][1] = "2025-06-01"

    client.get_json.return_value = response

    with pytest.raises(
        OpenMeteoResponseError,
        match="Duplicate weather dates",
    ):
        api.fetch_daily_weather(
            [location],
            START_DATE,
            END_DATE,
        )


def test_incomplete_date_coverage(
    api,
    client,
    location,
):

    response = make_response()

    for column in response["daily"]:
        response["daily"][column] = response["daily"][column][:-1]

    client.get_json.return_value = response

    with pytest.raises(
        OpenMeteoResponseError,
        match="Unexpected date coverage",
    ):
        api.fetch_daily_weather(
            [location],
            START_DATE,
            END_DATE,
        )


def test_unexpected_response_count(
    api,
    client,
    location,
):

    client.get_json.return_value = [
        make_response(),
        make_response(),
    ]

    with pytest.raises(
        OpenMeteoResponseError,
        match="Response count",
    ):
        api.fetch_daily_weather(
            [location],
            START_DATE,
            END_DATE,
        )


def test_unexpected_location(
    api,
    client,
    location,
):

    client.get_json.return_value = make_response(
        latitude=48.13,
        longitude=11.58,
    )

    with pytest.raises(
        OpenMeteoResponseError,
        match="Unexpected response location",
    ):
        api.fetch_daily_weather(
            [location],
            START_DATE,
            END_DATE,
        )


def test_unexpected_timezone(
    api,
    client,
    location,
):

    response = make_response()

    response["timezone"] = "GMT"

    client.get_json.return_value = response

    with pytest.raises(
        OpenMeteoResponseError,
        match="Unexpected response timezone",
    ):
        api.fetch_daily_weather(
            [location],
            START_DATE,
            END_DATE,
        )
