"""Extract daily observations using the GBIF Search API."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd

from best_bird_pipeline.extract.gbif_client import GBIFClient

logger = logging.getLogger(__name__)

SEARCH_ENDPOINT = "occurrence/search"
SPECIES_MATCH_ENDPOINT = "species/match"

MAX_PAGE_SIZE = 300
MAX_SEARCH_RECORDS = 100_000

BASE_FILTERS = {
    "country": "DE",
    "hasCoordinate": "true",
    "hasGeospatialIssue": "false",
    "occurrenceStatus": "PRESENT",
}


class GBIFSearchLimitError(RuntimeError):
    """Raised when a search exceeds the GBIF API limit."""


class GBIFTaxonMatchError(ValueError):
    """Raised when a species cannot be matched reliably."""


class GBIFSearchResponseError(RuntimeError):
    """Raised when a search response is inconsistent."""


class GBIFSearchAPI:
    """Retrieve bird observations through the GBIF Search API."""

    def __init__(self, client: GBIFClient) -> None:
        """Initialize the Search API."""

        self.client = client

    def resolve_taxon_key(
        self,
        scientific_name: str,
    ) -> int:
        """Resolve a scientific name to a GBIF taxon key."""

        result = self.client.get_json(
            SPECIES_MATCH_ENDPOINT,
            params={
                "name": scientific_name,
                "rank": "SPECIES",
                "strict": "true",
            },
        )

        match_type = result.get("matchType")
        rank = result.get("rank")
        confidence = result.get("confidence", 0)

        if match_type != "EXACT" or rank != "SPECIES" or confidence < 95:
            raise GBIFTaxonMatchError(
                f"Unreliable taxon match for {scientific_name}: "
                f"matchType={match_type}, "
                f"rank={rank}, confidence={confidence}"
            )

        if result.get("synonym"):
            taxon_key = result.get("acceptedUsageKey")
        else:
            taxon_key = result.get("usageKey")

        if not isinstance(taxon_key, int):
            raise GBIFTaxonMatchError(f"No valid taxon key for {scientific_name}.")

        logger.info(
            "Resolved %s to taxon key %s",
            scientific_name,
            taxon_key,
        )

        return taxon_key

    def resolve_taxon_keys(
        self,
        scientific_names: list[str],
    ) -> dict[str, int]:
        """Resolve multiple scientific names."""

        return {name: self.resolve_taxon_key(name) for name in scientific_names}

    def build_search_params(
        self,
        observation_date: date,
        taxon_keys: dict[str, int],
    ) -> dict[str, Any]:
        """Build query parameters for a daily search."""

        if not taxon_keys:
            raise ValueError("At least one taxon key is required.")

        return {
            **BASE_FILTERS,
            "eventDate": observation_date.isoformat(),
            "taxonKey": sorted(set(taxon_keys.values())),
        }

    def count_observations(
        self,
        observation_date: date,
        taxon_keys: dict[str, int],
    ) -> int:
        """Return the number of matching observations."""

        params = self.build_search_params(
            observation_date=observation_date,
            taxon_keys=taxon_keys,
        )

        result = self.client.get_json(
            SEARCH_ENDPOINT,
            params={
                **params,
                "limit": 0,
            },
        )

        return result["count"]

    def fetch_daily_observations(
        self,
        observation_date: date,
        taxon_keys: dict[str, int],
    ) -> pd.DataFrame:
        """Retrieve all matching observations for one day."""

        params = self.build_search_params(
            observation_date=observation_date,
            taxon_keys=taxon_keys,
        )

        expected_count = self.count_observations(
            observation_date=observation_date,
            taxon_keys=taxon_keys,
        )

        logger.info(
            "Found %s observations for %s",
            expected_count,
            observation_date,
        )

        if expected_count > MAX_SEARCH_RECORDS:
            raise GBIFSearchLimitError(
                f"Search for {observation_date} returned "
                f"{expected_count} records. "
                "Use the GBIF Batch Download API."
            )

        if expected_count == 0:
            return pd.DataFrame()

        records: list[dict[str, Any]] = []
        offset = 0

        while offset < MAX_SEARCH_RECORDS:
            limit = min(
                MAX_PAGE_SIZE,
                MAX_SEARCH_RECORDS - offset,
            )

            result = self.client.get_json(
                SEARCH_ENDPOINT,
                params={
                    **params,
                    "limit": limit,
                    "offset": offset,
                },
            )

            page = result["results"]
            end_of_records = result["endOfRecords"]

            records.extend(page)

            logger.info(
                "Fetched %s records for %s (%s/%s)",
                len(page),
                observation_date,
                len(records),
                expected_count,
            )

            if end_of_records:
                break

            if not page:
                raise GBIFSearchResponseError(
                    "Received an empty page before the end of the search."
                )

            offset += len(page)

        else:
            raise GBIFSearchLimitError("Pagination reached the maximum search limit.")

        if len(records) != expected_count:
            raise GBIFSearchResponseError(
                f"Expected {expected_count} records, but received {len(records)}."
            )

        dataframe = pd.DataFrame.from_records(records)

        if "key" not in dataframe.columns:
            raise GBIFSearchResponseError("Missing GBIF occurrence key.")

        if dataframe["key"].isna().any() or dataframe["key"].duplicated().any():
            raise GBIFSearchResponseError("Missing or duplicate GBIF occurrence keys.")

        logger.info(
            "Successfully extracted %s records for %s",
            len(dataframe),
            observation_date,
        )

        return dataframe
