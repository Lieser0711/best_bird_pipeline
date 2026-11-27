"""Retrieve dataset-level occurrence counts from GBIF."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd

from best_bird_pipeline.extract.gbif_api import (
    BASE_FILTERS,
    SEARCH_ENDPOINT,
)
from best_bird_pipeline.extract.gbif_client import GBIFClient

logger = logging.getLogger(__name__)

FACET_LIMIT = 100

AVAILABILITY_COLUMNS = [
    "period_start",
    "period_end",
    "dataset_key",
    "observation_count",
]


class GBIFAvailabilityError(RuntimeError):
    """Raised when an availability response is invalid."""


class GBIFAvailabilityAPI:
    """Retrieve occurrence counts grouped by GBIF dataset."""

    def __init__(self, client: GBIFClient) -> None:
        self.client = client

    @staticmethod
    def build_availability_params(
        start_date: date,
        end_date: date,
        taxon_keys: dict[str, int],
        facet_offset: int = 0,
    ) -> dict[str, Any]:
        """Build parameters for a dataset facet request."""

        if start_date > end_date:
            raise ValueError(
                "Start date must not be after end date."
            )

        if not taxon_keys:
            raise ValueError("Taxon keys must not be empty.")

        if facet_offset < 0:
            raise ValueError("Facet offset must not be negative.")

        event_date = (
            start_date.isoformat()
            if start_date == end_date
            else f"{start_date.isoformat()},{end_date.isoformat()}"
        )

        return {
            **BASE_FILTERS,
            "taxonKey": sorted(set(taxon_keys.values())),
            "eventDate": event_date,
            "limit": 0,
            "facet": "datasetKey",
            "facetLimit": FACET_LIMIT,
            "facetOffset": facet_offset,
        }

    @staticmethod
    def parse_dataset_counts(
        response: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Extract dataset counts from a GBIF response."""

        facets = response.get("facets", [])

        for facet in facets:
            if facet.get("field") == "DATASET_KEY":
                return facet["counts"]

        if response["count"] == 0:
            return []

        raise GBIFAvailabilityError(
            "Dataset facet missing from GBIF response."
        )

    def fetch_availability(
        self,
        start_date: date,
        end_date: date,
        taxon_keys: dict[str, int],
    ) -> pd.DataFrame:
        """Retrieve dataset counts for an observation period."""

        records = []
        seen_datasets = set()
        facet_offset = 0
        expected_count = None

        while True:
            params = self.build_availability_params(
                start_date=start_date,
                end_date=end_date,
                taxon_keys=taxon_keys,
                facet_offset=facet_offset,
            )

            response = self.client.get_json(
                SEARCH_ENDPOINT,
                params=params,
            )

            total_count = response["count"]

            if expected_count is None:
                expected_count = total_count
            elif total_count != expected_count:
                raise GBIFAvailabilityError(
                    "Total occurrence count changed during pagination."
                )

            dataset_counts = self.parse_dataset_counts(response)

            for entry in dataset_counts:
                dataset_key = entry["name"]
                observation_count = entry["count"]

                if dataset_key in seen_datasets:
                    raise GBIFAvailabilityError(
                        f"Duplicate dataset: {dataset_key}"
                    )

                if (
                    not isinstance(observation_count, int)
                    or observation_count < 0
                ):
                    raise GBIFAvailabilityError(
                        f"Invalid count for dataset: {dataset_key}"
                    )

                seen_datasets.add(dataset_key)

                records.append({
                    "period_start": start_date,
                    "period_end": end_date,
                    "dataset_key": dataset_key,
                    "observation_count": observation_count,
                })

            if len(dataset_counts) < FACET_LIMIT:
                break

            facet_offset += len(dataset_counts)

        actual_count = sum(
            record["observation_count"]
            for record in records
        )

        if actual_count != expected_count:
            raise GBIFAvailabilityError(
                f"Expected {expected_count} observations, "
                f"but received {actual_count} across datasets."
            )

        dataframe = pd.DataFrame(
            records,
            columns=AVAILABILITY_COLUMNS,
        )

        logger.info(
            "Retrieved availability for %s to %s: "
            "%d observations across %d datasets.",
            start_date,
            end_date,
            actual_count,
            len(dataframe),
        )

        return dataframe


