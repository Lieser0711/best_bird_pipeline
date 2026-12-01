from unittest.mock import Mock

import pytest
import requests
import responses

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.open_meteo_client import (
    OpenMeteoClient,
)

BASE_URL = "https://archive-api.open-meteo.com/v1"

ARCHIVE_URL = f"{BASE_URL}/archive"


@pytest.fixture
def settings():

    return Settings(
        _env_file=None,
        s3_bucket_name="test-bucket",
        open_meteo_base_url=BASE_URL,
        http_timeout_seconds=10,
        http_max_retries=3,
    )


@responses.activate
def test_get_json(settings):

    responses.add(
        responses.GET,
        ARCHIVE_URL,
        json={"daily": {"time": ["2025-06-01"]}},
        status=200,
    )

    with OpenMeteoClient(settings) as client:
        result = client.get_json("archive")

    assert result == {
        "daily": {
            "time": ["2025-06-01"],
        }
    }


@responses.activate
def test_get_json_multiple_locations(settings):

    payload = [
        {"latitude": 53.55},
        {"latitude": 52.52},
    ]

    responses.add(
        responses.GET,
        ARCHIVE_URL,
        json=payload,
        status=200,
    )

    with OpenMeteoClient(settings) as client:
        result = client.get_json("archive")

    assert result == payload


@responses.activate
def test_bad_request_is_not_retried(settings):

    responses.add(
        responses.GET,
        ARCHIVE_URL,
        status=400,
    )

    with (
        OpenMeteoClient(settings) as client,
        pytest.raises(requests.HTTPError),
    ):
        client.get_json("archive")

    assert len(responses.calls) == 1


@responses.activate
def test_rate_limit_is_retried(settings):

    responses.add(
        responses.GET,
        ARCHIVE_URL,
        status=429,
        headers={"Retry-After": "0"},
    )

    responses.add(
        responses.GET,
        ARCHIVE_URL,
        json={"success": True},
        status=200,
    )

    with OpenMeteoClient(settings) as client:
        result = client.get_json("archive")

    assert result == {"success": True}

    assert len(responses.calls) == 2


@responses.activate
def test_server_error_is_retried(settings):

    responses.add(
        responses.GET,
        ARCHIVE_URL,
        status=503,
        headers={"Retry-After": "0"},
    )

    responses.add(
        responses.GET,
        ARCHIVE_URL,
        json={"success": True},
        status=200,
    )

    with OpenMeteoClient(settings) as client:
        result = client.get_json("archive")

    assert result == {"success": True}

    assert len(responses.calls) == 2


@responses.activate
def test_retry_limit(settings):

    for _ in range(3):
        responses.add(
            responses.GET,
            ARCHIVE_URL,
            status=503,
            headers={"Retry-After": "0"},
        )

    with (
        OpenMeteoClient(settings) as client,
        pytest.raises(requests.HTTPError),
    ):
        client.get_json("archive")

    assert len(responses.calls) == 3


def test_external_session_is_not_closed(settings):

    session = Mock(spec=requests.Session)

    session.headers = {}

    with OpenMeteoClient(
        settings,
        session=session,
    ):
        pass

    session.close.assert_not_called()


def test_internal_session_is_closed(settings):

    client = OpenMeteoClient(settings)

    client.session.close = Mock()

    with client:
        pass

    client.session.close.assert_called_once()
