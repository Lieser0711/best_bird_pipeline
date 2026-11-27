"""Unit tests for the GBIF HTTP client."""

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from unittest.mock import Mock

import pytest
import requests
import responses
from tenacity import RetryCallState, Retrying

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.gbif_client import (
    GBIFClient,
    WaitForRetry,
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


def test_ssl_error_is_not_retryable():
    """Do not retry SSL certificate errors."""

    exception = requests.exceptions.SSLError()

    assert is_retryable_error(exception) is False


def test_chunked_encoding_error_is_retryable():
    """Retry interrupted streaming downloads."""

    exception = requests.exceptions.ChunkedEncodingError()

    assert is_retryable_error(exception) is True


def test_http_error_without_response():
    """Do not retry HTTP errors without a response."""

    exception = requests.exceptions.HTTPError()

    assert is_retryable_error(exception) is False


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (429, True),
        (500, True),
        (502, True),
        (503, True),
        (504, True),
        (400, False),
        (401, False),
        (403, False),
        (404, False),
        (501, False),
    ],
)
def test_retryable_http_status_codes(status_code, expected):
    """Classify HTTP status codes correctly."""

    response = requests.Response()
    response.status_code = status_code

    exception = requests.exceptions.HTTPError(
        response=response,
    )

    assert is_retryable_error(exception) is expected


def make_retry_state(exception):
    """Create a retry state containing an exception."""

    retry_state = RetryCallState(
        retry_object=Retrying(),
        fn=None,
        args=(),
        kwargs={},
    )

    retry_state.set_exception(
        (
            type(exception),
            exception,
            exception.__traceback__,
        )
    )

    return retry_state


@pytest.mark.parametrize(
    ("retry_after", "expected"),
    [
        ("1", 1.0),
        ("30", 30.0),
        ("2.5", 2.5),
        ("0", 0.0),
        ("-10", 0.0),
    ],
)
def test_retry_after_seconds(retry_after, expected):
    """Respect numeric Retry-After headers."""

    response = requests.Response()
    response.status_code = 429
    response.headers["Retry-After"] = retry_after

    exception = requests.exceptions.HTTPError(
        response=response,
    )

    retry_state = make_retry_state(exception)

    wait = WaitForRetry()

    assert wait(retry_state) == expected


def test_retry_after_future_date():
    """Calculate waiting time from an HTTP date."""

    retry_date = datetime.now(UTC) + timedelta(seconds=30)

    response = requests.Response()
    response.status_code = 429
    response.headers["Retry-After"] = format_datetime(
        retry_date,
        usegmt=True,
    )

    exception = requests.exceptions.HTTPError(
        response=response,
    )

    retry_state = make_retry_state(exception)

    wait = WaitForRetry()

    waiting_time = wait(retry_state)

    assert 28 <= waiting_time <= 30


def test_retry_after_past_date():
    """Return zero when the retry date is in the past."""

    retry_date = datetime.now(UTC) - timedelta(seconds=30)

    response = requests.Response()
    response.status_code = 429
    response.headers["Retry-After"] = format_datetime(
        retry_date,
        usegmt=True,
    )

    exception = requests.exceptions.HTTPError(
        response=response,
    )

    retry_state = make_retry_state(exception)

    wait = WaitForRetry()

    assert wait(retry_state) == 0.0


@pytest.mark.parametrize(
    "retry_after",
    [
        None,
        "",
        "invalid-header",
    ],
)
def test_retry_after_fallback(retry_after):
    """Use exponential backoff for invalid headers."""

    response = requests.Response()
    response.status_code = 503

    if retry_after is not None:
        response.headers["Retry-After"] = retry_after

    exception = requests.exceptions.HTTPError(
        response=response,
    )

    retry_state = make_retry_state(exception)

    wait = WaitForRetry()

    wait.fallback = Mock(return_value=5.0)

    assert wait(retry_state) == 5.0

    wait.fallback.assert_called_once_with(retry_state)


def test_network_error_uses_fallback():
    """Use exponential backoff for network errors."""

    retry_state = make_retry_state(requests.exceptions.ConnectionError())

    wait = WaitForRetry()

    wait.fallback = Mock(return_value=3.0)

    assert wait(retry_state) == 3.0

    wait.fallback.assert_called_once_with(retry_state)


@responses.activate
def test_download_file(client, tmp_path):
    """Download a file and create the destination directory."""

    url = "https://api.gbif.org/download/test.zip"

    content = b"example file content"

    responses.get(
        url,
        body=content,
        status=200,
    )

    destination = tmp_path / "downloads" / "test.zip"

    result = client.download_file(
        url=url,
        destination=destination,
    )

    assert result == destination
    assert destination.exists()
    assert destination.read_bytes() == content

    temporary_path = destination.with_suffix(".zip.part")

    assert not temporary_path.exists()
    assert len(responses.calls) == 1


@responses.activate
def test_download_file_retries(client, tmp_path):
    """Retry temporary download failures."""

    url = "https://api.gbif.org/download/test.zip"

    responses.get(
        url,
        status=503,
    )

    responses.get(
        url,
        body=b"successful download",
        status=200,
    )

    destination = tmp_path / "test.zip"

    result = client.download_file(
        url=url,
        destination=destination,
    )

    assert result.read_bytes() == b"successful download"
    assert len(responses.calls) == 2

    assert not destination.with_suffix(".zip.part").exists()


@pytest.mark.parametrize(
    "url",
    [
        "http://api.gbif.org/download/test.zip",
        "https://example.com/test.zip",
        "https://fakegbif.org/test.zip",
        "https://gbif.org.example.com/test.zip",
        "https:///test.zip",
        "/test.zip",
    ],
)
def test_invalid_download_url(client, tmp_path, url):
    """Reject URLs outside the allowed GBIF HTTPS domain."""

    destination = tmp_path / "test.zip"

    with pytest.raises(
        ValueError,
        match="Expected an HTTPS download URL from GBIF",
    ):
        client.download_file(
            url=url,
            destination=destination,
        )

    assert not destination.exists()


@responses.activate
def test_download_failure_cleanup(client, tmp_path):
    """Remove temporary files after a failed download."""

    url = "https://api.gbif.org/download/test.zip"

    responses.get(
        url,
        status=503,
    )

    destination = tmp_path / "test.zip"

    with pytest.raises(requests.exceptions.HTTPError):
        client.download_file(
            url=url,
            destination=destination,
        )

    assert len(responses.calls) == 3
    assert not destination.exists()
    assert not destination.with_suffix(".zip.part").exists()


def test_interrupted_stream_cleanup(
    client,
    tmp_path,
    monkeypatch,
):
    """Remove partially downloaded files after interruption."""

    url = "https://api.gbif.org/download/test.zip"

    destination = tmp_path / "test.zip"

    def interrupted_stream():
        yield b"partial file content"

        raise requests.exceptions.ChunkedEncodingError("Connection interrupted.")

    response = Mock()

    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)

    response.iter_content.side_effect = lambda **kwargs: interrupted_stream()

    mocked_get = Mock(return_value=response)

    monkeypatch.setattr(
        client.session,
        "get",
        mocked_get,
    )

    with pytest.raises(requests.exceptions.ChunkedEncodingError):
        client.download_file(
            url=url,
            destination=destination,
        )

    assert mocked_get.call_count == 3
    assert not destination.exists()
    assert not destination.with_suffix(".zip.part").exists()


def test_owned_session_is_closed(settings, monkeypatch):
    """Close sessions owned by the client."""

    session = Mock(spec=requests.Session)
    session.headers = {}

    monkeypatch.setattr(
        "best_bird_pipeline.extract.gbif_client.requests.Session",
        lambda: session,
    )

    with GBIFClient(settings) as client:
        assert client.session is session

    session.close.assert_called_once()


def test_external_session_is_not_closed(settings):
    """Do not close externally managed sessions."""

    session = Mock(spec=requests.Session)
    session.headers = {}

    with GBIFClient(
        settings=settings,
        session=session,
    ) as client:
        assert client.session is session

    session.close.assert_not_called()


def test_session_closed_after_exception(
    settings,
    monkeypatch,
):
    """Release resources even when an exception occurs."""

    session = Mock(spec=requests.Session)
    session.headers = {}

    monkeypatch.setattr(
        "best_bird_pipeline.extract.gbif_client.requests.Session",
        lambda: session,
    )

    with (
        pytest.raises(RuntimeError, match="Test error"),
        GBIFClient(settings),
    ):
        raise RuntimeError("Test error")

    session.close.assert_called_once()
