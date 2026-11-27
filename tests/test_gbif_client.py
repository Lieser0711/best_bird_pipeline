"""Unit tests for the GBIF HTTP client."""

import pytest
import requests
import responses

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.gbif_client import (
    GBIFClient,
    is_retryable_error,
)

BASE_URL = "https://api.gbif.org/v1"
SEARCH_URL = f"{BASE_URL}/occurrence/search"
DOWNLOAD_URL = f"{BASE_URL}/occurrence/download/request"


@pytest.fixture
def settings():
    """Provide isolated application settings."""

    return Settings(
        _env_file=None,
        s3_bucket_name="test-bucket",
        gbif_base_url=BASE_URL,
        gbif_username="test-user",
        gbif_password="test-password",
        http_timeout_seconds=10,
        http_max_retries=3,
    )


@pytest.fixture
def client(settings, monkeypatch):
    """Provide a client without retry waiting times."""

    monkeypatch.setattr(
        "best_bird_pipeline.extract.gbif_client.WaitForRetry.__call__",
        lambda self, retry_state: 0,
    )

    with GBIFClient(settings) as gbif_client:
        yield gbif_client


@responses.activate
def test_get_json(client):
    """Return decoded JSON data."""

    responses.get(
        SEARCH_URL,
        json={"count": 10, "results": []},
        status=200,
    )

    result = client.get_json("occurrence/search")

    assert result["count"] == 10
    assert len(responses.calls) == 1


@responses.activate
def test_get_with_parameters(client):
    """Forward query parameters to GBIF."""

    responses.get(
        SEARCH_URL,
        json={"count": 5},
        match=[
            responses.matchers.query_param_matcher({"country": "DE", "limit": "300"})
        ],
    )

    result = client.get_json(
        "occurrence/search",
        params={
            "country": "DE",
            "limit": 300,
        },
    )

    assert result["count"] == 5


@responses.activate
def test_retry_after_server_error(client):
    """Retry a temporary server error."""

    responses.get(
        SEARCH_URL,
        status=503,
    )

    responses.get(
        SEARCH_URL,
        status=200,
        json={"count": 10},
    )

    result = client.get_json("occurrence/search")

    assert result["count"] == 10
    assert len(responses.calls) == 2


@responses.activate
def test_retry_after_rate_limit(client):
    """Retry after a rate-limit response."""

    responses.get(
        SEARCH_URL,
        status=429,
        headers={"Retry-After": "1"},
    )

    responses.get(
        SEARCH_URL,
        status=200,
        json={"count": 10},
    )

    result = client.get_json("occurrence/search")

    assert result["count"] == 10
    assert len(responses.calls) == 2


@responses.activate
def test_bad_request_is_not_retried(client):
    """Fail immediately for an invalid request."""

    responses.get(
        SEARCH_URL,
        status=400,
    )

    with pytest.raises(requests.exceptions.HTTPError):
        client.get_json("occurrence/search")

    assert len(responses.calls) == 1


@responses.activate
def test_maximum_attempts(client):
    """Stop after the configured number of attempts."""

    responses.get(
        SEARCH_URL,
        status=503,
    )

    with pytest.raises(requests.exceptions.HTTPError):
        client.get_json("occurrence/search")

    assert len(responses.calls) == 3


@responses.activate
def test_post_request(client):
    """Submit an authenticated download request."""

    payload = {
        "creator": "test-user",
        "format": "SIMPLE_CSV",
    }

    responses.post(
        DOWNLOAD_URL,
        body="0001234-123456789",
        status=201,
        match=[responses.matchers.json_params_matcher(payload)],
    )

    response = client.post(
        "occurrence/download/request",
        payload=payload,
        authenticated=True,
    )

    assert response.text == "0001234-123456789"

    request = responses.calls[0].request

    assert request.headers["Authorization"].startswith("Basic ")


@responses.activate
def test_post_is_not_retried(client):
    """Avoid duplicate download requests."""

    responses.post(
        DOWNLOAD_URL,
        status=503,
    )

    with pytest.raises(requests.exceptions.HTTPError):
        client.post(
            "occurrence/download/request",
            payload={"format": "SIMPLE_CSV"},
            authenticated=True,
        )

    assert len(responses.calls) == 1


def test_missing_credentials(settings):
    """Reject authenticated requests without credentials."""

    settings.gbif_username = None
    settings.gbif_password = None

    with (
        GBIFClient(settings) as client,
        pytest.raises(
            ValueError,
            match="GBIF credentials are missing",
        ),
    ):
        client.post(
            "occurrence/download/request",
            payload={},
            authenticated=True,
        )


@pytest.mark.parametrize(
    "exception",
    [
        requests.exceptions.Timeout(),
        requests.exceptions.ConnectionError(),
    ],
)
def test_retryable_network_errors(exception):
    """Recognize temporary network errors."""

    assert is_retryable_error(exception) is True


def test_non_retryable_error():
    """Do not retry unrelated application errors."""

    assert is_retryable_error(ValueError()) is False
