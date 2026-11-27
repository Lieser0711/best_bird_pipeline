"""Reusable HTTP client for the GBIF REST API."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Self
from urllib.parse import urlparse

import requests
from tenacity import (
    Retrying,
    before_sleep_log,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)
from tenacity.wait import wait_base

from best_bird_pipeline.config import Settings

logger = logging.getLogger(__name__)


RETRYABLE_STATUS_CODES = frozenset(
    {
        429,
        500,
        502,
        503,
        504,
    }
)


def is_retryable_error(exception: BaseException) -> bool:
    """Determine whether an HTTP error is temporary."""

    if isinstance(
        exception,
        requests.exceptions.SSLError,
    ):
        return False

    if isinstance(
        exception,
        (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.ChunkedEncodingError,
        ),
    ):
        return True

    if isinstance(
        exception,
        requests.exceptions.HTTPError,
    ):
        response = exception.response

        return response is not None and response.status_code in RETRYABLE_STATUS_CODES

    return False


class WaitForRetry(wait_base):
    """Respect Retry-After or use exponential backoff."""

    def __init__(self) -> None:
        self.fallback = wait_exponential_jitter(
            initial=1,
            max=60,
        )

    def __call__(self, retry_state) -> float:
        """Calculate the waiting time before a retry."""

        outcome = retry_state.outcome

        if outcome is not None and outcome.failed:
            exception = outcome.exception()

            if isinstance(
                exception,
                requests.exceptions.HTTPError,
            ):
                response = exception.response

                if response is not None:
                    retry_after = response.headers.get("Retry-After")

                    if retry_after:
                        try:
                            return max(
                                0.0,
                                float(retry_after),
                            )
                        except ValueError:
                            try:
                                retry_date = parsedate_to_datetime(retry_after)

                                if retry_date.tzinfo is None:
                                    retry_date = retry_date.replace(tzinfo=UTC)

                                return max(
                                    0.0,
                                    (retry_date - datetime.now(UTC)).total_seconds(),
                                )

                            except (ValueError, TypeError):
                                pass

        return self.fallback(retry_state)


class GBIFClient:
    """Manage HTTP communication with GBIF."""

    def __init__(
        self,
        settings: Settings,
        session: requests.Session | None = None,
    ) -> None:
        """Initialize the GBIF client."""

        self.base_url = settings.gbif_base_url.rstrip("/")
        self.timeout = settings.http_timeout_seconds
        self.max_attempts = settings.http_max_retries

        self.username = settings.gbif_username
        self.password = settings.gbif_password

        self._owns_session = session is None

        self.session = session if session is not None else requests.Session()

        self.session.headers.update(
            {
                "User-Agent": "best-bird-pipeline/0.1.0",
            }
        )

    def _get_auth(self) -> tuple[str, str]:
        """Return GBIF credentials for authenticated requests."""

        if not self.username or not self.password:
            raise ValueError("GBIF credentials are missing.")

        return (
            self.username,
            self.password.get_secret_value(),
        )

    def _request(
        self,
        method: str,
        endpoint: str,
        *,
        authenticated: bool = False,
        **kwargs: Any,
    ) -> requests.Response:
        """Execute an HTTP request."""

        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        auth = self._get_auth() if authenticated else None

        logger.debug(
            "Sending %s request to %s",
            method,
            url,
        )

        response = self.session.request(
            method=method,
            url=url,
            timeout=self.timeout,
            auth=auth,
            **kwargs,
        )

        response.raise_for_status()

        logger.debug(
            "Received HTTP status %s from %s",
            response.status_code,
            url,
        )

        return response

    def get(
        self,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> requests.Response:
        """Execute a GET request with automatic retries."""

        retrying = Retrying(
            stop=stop_after_attempt(self.max_attempts),
            wait=WaitForRetry(),
            retry=retry_if_exception(is_retryable_error),
            before_sleep=before_sleep_log(
                logger,
                logging.WARNING,
            ),
            reraise=True,
        )

        return retrying(
            self._request,
            "GET",
            endpoint,
            params=params,
        )

    def get_json(
        self,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """Execute a GET request and decode its JSON response."""

        response = self.get(
            endpoint=endpoint,
            params=params,
        )

        return response.json()

    def post(
        self,
        endpoint: str,
        *,
        payload: dict[str, Any],
        authenticated: bool = False,
    ) -> requests.Response:
        """Execute a POST request without automatic retries."""

        return self._request(
            "POST",
            endpoint,
            authenticated=authenticated,
            json=payload,
        )

    def _download_once(
        self,
        url: str,
        destination: Path,
    ) -> None:
        """Download a file using streamed HTTP requests."""

        temporary_path = destination.with_suffix(destination.suffix + ".part")

        try:
            with self.session.get(
                url,
                stream=True,
                timeout=self.timeout,
            ) as response:
                response.raise_for_status()

                with temporary_path.open("wb") as file:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            file.write(chunk)

            temporary_path.replace(destination)

        finally:
            temporary_path.unlink(missing_ok=True)

    def download_file(
        self,
        url: str,
        destination: Path,
    ) -> Path:
        """Download a file with automatic retries."""

        parsed_url = urlparse(url)

        if (
            parsed_url.scheme != "https"
            or not parsed_url.hostname
            or not (
                parsed_url.hostname == "gbif.org"
                or parsed_url.hostname.endswith(".gbif.org")
            )
        ):
            raise ValueError("Expected an HTTPS download URL from GBIF.")

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        retrying = Retrying(
            stop=stop_after_attempt(self.max_attempts),
            wait=WaitForRetry(),
            retry=retry_if_exception(is_retryable_error),
            before_sleep=before_sleep_log(
                logger,
                logging.WARNING,
            ),
            reraise=True,
        )

        retrying(
            self._download_once,
            url,
            destination,
        )

        logger.info(
            "Downloaded file to %s",
            destination,
        )

        return destination

    def close(self) -> None:
        """Close the HTTP session if owned by this client."""

        if self._owns_session:
            self.session.close()

    def __enter__(self) -> Self:
        """Enter the client context."""

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ) -> None:
        """Release resources when leaving the context."""

        self.close()
