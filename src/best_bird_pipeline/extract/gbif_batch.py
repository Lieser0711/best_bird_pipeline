"""Extract historical observations using GBIF batch downloads."""

from __future__ import annotations

import logging
import time
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZipFile

import pandas as pd

from best_bird_pipeline.config import Settings
from best_bird_pipeline.extract.gbif_client import GBIFClient

logger = logging.getLogger(__name__)


DOWNLOAD_REQUEST_ENDPOINT = "occurrence/download/request"
DOWNLOAD_STATUS_ENDPOINT = "occurrence/download"

PENDING_STATUSES = frozenset(
    {
        "PREPARING",
        "RUNNING",
        "SUSPENDED",
    }
)

FAILED_STATUSES = frozenset(
    {
        "FAILED",
        "CANCELLED",
        "KILLED",
        "FILE_ERASED",
    }
)


class GBIFBatchDownloadError(RuntimeError):
    """Raised when a GBIF batch download fails."""


class GBIFBatchTimeoutError(TimeoutError):
    """Raised when a batch download exceeds its timeout."""


class GBIFBatchAPI:
    """Retrieve observations using asynchronous GBIF downloads."""

    def __init__(
        self,
        client: GBIFClient,
        settings: Settings,
    ) -> None:
        """Initialize the Batch Download API."""

        self.client = client

        self.username = settings.gbif_username
        self.email = settings.gbif_email

        self.poll_interval = settings.gbif_poll_interval_seconds

        self.batch_timeout = settings.gbif_batch_timeout_seconds

    def build_predicate(
        self,
        start_date: date,
        end_date: date,
        taxon_keys: dict[str, int],
    ) -> dict[str, Any]:
        """Build a predicate for a GBIF batch download."""

        if start_date > end_date:
            raise ValueError("start_date must not exceed end_date.")

        if not taxon_keys:
            raise ValueError("At least one taxon key is required.")

        return {
            "type": "and",
            "predicates": [
                {
                    "type": "equals",
                    "key": "COUNTRY",
                    "value": "DE",
                },
                {
                    "type": "in",
                    "key": "TAXON_KEY",
                    "values": [str(key) for key in sorted(set(taxon_keys.values()))],
                },
                {
                    "type": "greaterThanOrEquals",
                    "key": "EVENT_DATE",
                    "value": start_date.isoformat(),
                },
                {
                    "type": "lessThanOrEquals",
                    "key": "EVENT_DATE",
                    "value": end_date.isoformat(),
                },
                {
                    "type": "isNotNull",
                    "parameter": "YEAR",
                },
                {
                    "type": "isNotNull",
                    "parameter": "MONTH",
                },
                {
                    "type": "isNotNull",
                    "parameter": "DAY",
                },
                {
                    "type": "equals",
                    "key": "HAS_COORDINATE",
                    "value": "true",
                },
                {
                    "type": "equals",
                    "key": "HAS_GEOSPATIAL_ISSUE",
                    "value": "false",
                },
                {
                    "type": "equals",
                    "key": "OCCURRENCE_STATUS",
                    "value": "PRESENT",
                },
            ],
        }

    def build_payload(
        self,
        start_date: date,
        end_date: date,
        taxon_keys: dict[str, int],
    ) -> dict[str, Any]:
        """Build the complete download request payload."""

        if not self.username or not self.email:
            raise ValueError("GBIF username and email are required.")

        return {
            "creator": self.username,
            "notificationAddresses": [self.email],
            "sendNotification": False,
            "format": "SIMPLE_CSV",
            "predicate": self.build_predicate(
                start_date=start_date,
                end_date=end_date,
                taxon_keys=taxon_keys,
            ),
        }

    def submit_download(
        self,
        start_date: date,
        end_date: date,
        taxon_keys: dict[str, int],
    ) -> str:
        """Submit a new GBIF download request."""

        payload = self.build_payload(
            start_date=start_date,
            end_date=end_date,
            taxon_keys=taxon_keys,
        )

        response = self.client.post(
            DOWNLOAD_REQUEST_ENDPOINT,
            payload=payload,
            authenticated=True,
        )

        download_key = response.text.strip()

        if not download_key:
            raise GBIFBatchDownloadError("GBIF returned an empty download key.")

        logger.info(
            "Submitted GBIF download %s for %s to %s",
            download_key,
            start_date,
            end_date,
        )

        return download_key

    def get_download_status(
        self,
        download_key: str,
    ) -> dict[str, Any]:
        """Retrieve metadata for an existing download."""

        return self.client.get_json(f"{DOWNLOAD_STATUS_ENDPOINT}/{download_key}")

    def wait_for_download(
        self,
        download_key: str,
    ) -> dict[str, Any]:
        """Poll GBIF until a download is ready."""

        deadline = time.monotonic() + self.batch_timeout

        while time.monotonic() < deadline:
            metadata = self.get_download_status(download_key)

            status = metadata.get("status")

            logger.info(
                "GBIF download %s status: %s",
                download_key,
                status,
            )

            if status == "SUCCEEDED":
                if not metadata.get("downloadLink"):
                    raise GBIFBatchDownloadError(
                        f"Download {download_key} has no download link."
                    )

                return metadata

            if status in FAILED_STATUSES:
                raise GBIFBatchDownloadError(
                    f"Download {download_key} ended with status {status}."
                )

            if status not in PENDING_STATUSES:
                raise GBIFBatchDownloadError(f"Unexpected download status: {status}")

            remaining = deadline - time.monotonic()

            if remaining > 0:
                time.sleep(
                    min(
                        self.poll_interval,
                        remaining,
                    )
                )

        raise GBIFBatchTimeoutError(
            f"Download {download_key} exceeded {self.batch_timeout} seconds."
        )

    def read_archive(
        self,
        archive_path: Path,
    ) -> pd.DataFrame:
        """Read occurrence records from a GBIF ZIP archive."""

        with ZipFile(archive_path) as archive:
            csv_files = [
                name
                for name in archive.namelist()
                if name.lower().endswith(".csv") and not name.startswith("__MACOSX/")
            ]

            if len(csv_files) != 1:
                raise GBIFBatchDownloadError(
                    "Expected exactly one CSV file "
                    f"in the archive, got {len(csv_files)}."
                )

            with archive.open(csv_files[0]) as file:
                dataframe = pd.read_csv(
                    file,
                    sep="\t",
                    dtype="string",
                    encoding="utf-8",
                )

        logger.info(
            "Read %s observations from %s",
            len(dataframe),
            archive_path,
        )

        return dataframe

    def fetch_download(
        self,
        download_key: str,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        """Retrieve an existing GBIF download."""

        metadata = self.wait_for_download(download_key)

        download_url = metadata["downloadLink"]

        with TemporaryDirectory() as directory:
            archive_path = Path(directory) / "occurrences.zip"

            self.client.download_file(
                url=download_url,
                destination=archive_path,
            )

            dataframe = self.read_archive(archive_path)

        expected_count = metadata.get("totalRecords")

        if expected_count is not None and len(dataframe) != expected_count:
            raise GBIFBatchDownloadError(
                f"Expected {expected_count} records, but received {len(dataframe)}."
            )

        if "gbifID" not in dataframe.columns:
            raise GBIFBatchDownloadError("Missing gbifID column.")

        if dataframe["gbifID"].isna().any() or dataframe["gbifID"].duplicated().any():
            raise GBIFBatchDownloadError("Missing or duplicate GBIF IDs.")

        return dataframe, metadata
