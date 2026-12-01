from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import requests
from tenacity import (
    RetryCallState,
    wait_exponential_jitter,
)
from tenacity.wait import wait_base

RETRYABLE_STATUS_CODES = frozenset(
    {
        429,
        500,
        502,
        503,
        504,
    }
)


def is_retryable_error(
    exception: BaseException,
) -> bool:
    """Determine whether an HTTP error should be retried."""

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

    def __call__(
        self,
        retry_state: RetryCallState,
    ) -> float:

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
                            pass

                        try:
                            retry_date = parsedate_to_datetime(retry_after)

                            if retry_date.tzinfo is None:
                                retry_date = retry_date.replace(tzinfo=UTC)

                            return max(
                                0.0,
                                (retry_date - datetime.now(UTC)).total_seconds(),
                            )

                        except (
                            ValueError,
                            TypeError,
                            OverflowError,
                        ):
                            pass

        return self.fallback(retry_state)
