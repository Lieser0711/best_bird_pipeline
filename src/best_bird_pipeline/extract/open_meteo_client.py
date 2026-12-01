"""Reusable HTTP client for the Open-Meteo REST API."""

from __future__ import annotations

import logging
from typing import Any, Self

import requests
from tenacity import (
    Retrying,
    before_sleep_log,
    retry_if_exception,
    stop_after_attempt,
)

from best_bird_pipeline.config import Settings
from best_bird_pipeline.utils.http import (
    WaitForRetry,
    is_retryable_error,
)

logger = logging.getLogger(__name__)


class OpenMeteoClient:
    """HTTP client for the Open-Meteo API."""

    def __init__(
        self,
        settings: Settings,
        session: requests.Session | None = None,
    ) -> None:

        self.base_url = settings.open_meteo_base_url.rstrip("/")

        self.timeout = settings.http_timeout_seconds

        self.max_attempts = settings.http_max_retries

        self._owns_session = session is None

        self.session = session if session is not None else requests.Session()

        self.session.headers.update(
            {
                "User-Agent": "best-bird-pipeline/0.1.0",
            }
        )

    def _request(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
    ) -> requests.Response:
        """Execute a single HTTP GET request."""

        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        response = self.session.get(
            url,
            params=params,
            timeout=self.timeout,
        )

        response.raise_for_status()

        return response

    def get(
        self,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> requests.Response:
        """Execute a GET request with retry handling."""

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
            endpoint,
            params,
        )

    def get_json(
        self,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any] | list[dict[str, Any]]:
        """Retrieve a JSON response."""

        response = self.get(
            endpoint,
            params=params,
        )

        return response.json()

    def close(self) -> None:
        """Close the internally managed HTTP session."""

        if self._owns_session:
            self.session.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ) -> None:
        self.close()
