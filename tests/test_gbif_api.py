"""Unit tests for the GBIF Search API."""

from datetime import date
from unittest.mock import Mock

import pytest

from best_bird_pipeline.extract.gbif_api import (
    GBIFSearchAPI,
    GBIFSearchLimitError,
    GBIFSearchResponseError,
    GBIFTaxonMatchError,
)
from best_bird_pipeline.extract.gbif_client import GBIFClient

TEST_DATE = date(2025, 1, 15)
TAXON_KEYS = {"Grus grus": 1001}


@pytest.fixture
def client():
    """Create a mocked GBIF HTTP client."""

    return Mock(spec=GBIFClient)


@pytest.fixture
def api(client):
    """Create a Search API with a mocked client."""

    return GBIFSearchAPI(client)


def test_resolve_taxon_key(api, client):
    """Resolve an exact species match."""

    client.get_json.return_value = {
        "usageKey": 1001,
        "matchType": "EXACT",
        "rank": "SPECIES",
        "confidence": 100,
    }

    result = api.resolve_taxon_key("Grus grus")

    assert result == 1001


def test_resolve_synonym(api, client):
    """Use the accepted taxon key for a synonym."""

    client.get_json.return_value = {
        "usageKey": 9999,
        "acceptedUsageKey": 1001,
        "synonym": True,
        "matchType": "EXACT",
        "rank": "SPECIES",
        "confidence": 100,
    }

    assert api.resolve_taxon_key("Example synonym") == 1001


@pytest.mark.parametrize(
    "response",
    [
        {
            "matchType": "NONE",
        },
        {
            "usageKey": 1001,
            "matchType": "FUZZY",
            "rank": "SPECIES",
            "confidence": 100,
        },
        {
            "usageKey": 1001,
            "matchType": "EXACT",
            "rank": "GENUS",
            "confidence": 100,
        },
    ],
)
def test_invalid_taxon_match(api, client, response):
    """Reject unreliable taxonomic matches."""

    client.get_json.return_value = response

    with pytest.raises(GBIFTaxonMatchError):
        api.resolve_taxon_key("Unknown species")


def test_resolve_multiple_taxon_keys(api, client):
    """Resolve multiple scientific names."""

    client.get_json.side_effect = [
        {
            "usageKey": 1001,
            "matchType": "EXACT",
            "rank": "SPECIES",
            "confidence": 100,
        },
        {
            "usageKey": 1002,
            "matchType": "EXACT",
            "rank": "SPECIES",
            "confidence": 100,
        },
    ]

    result = api.resolve_taxon_keys(["Grus grus", "Parus major"])

    assert result == {
        "Grus grus": 1001,
        "Parus major": 1002,
    }


def test_build_search_params(api):
    """Build the required GBIF search filters."""

    result = api.build_search_params(
        TEST_DATE,
        TAXON_KEYS,
    )

    assert result == {
        "country": "DE",
        "hasCoordinate": "true",
        "hasGeospatialIssue": "false",
        "occurrenceStatus": "PRESENT",
        "eventDate": "2025-01-15",
        "taxonKey": [1001],
    }


def test_empty_taxon_keys(api):
    """Prevent searches without species filters."""

    with pytest.raises(ValueError):
        api.build_search_params(TEST_DATE, {})


def test_count_observations(api, client):
    """Return the number of matching observations."""

    client.get_json.return_value = {"count": 850}

    result = api.count_observations(
        TEST_DATE,
        TAXON_KEYS,
    )

    assert result == 850

    params = client.get_json.call_args.kwargs["params"]

    assert params["limit"] == 0


def test_empty_search(api, client):
    """Return an empty DataFrame for an empty search."""

    client.get_json.return_value = {"count": 0}

    result = api.fetch_daily_observations(
        TEST_DATE,
        TAXON_KEYS,
    )

    assert result.empty
    assert client.get_json.call_count == 1


def test_single_page(api, client):
    """Retrieve observations from a single page."""

    client.get_json.side_effect = [
        {"count": 2},
        {
            "results": [
                {"key": 1, "individualCount": 5},
                {"key": 2, "individualCount": 10},
            ],
            "endOfRecords": True,
        },
    ]

    result = api.fetch_daily_observations(
        TEST_DATE,
        TAXON_KEYS,
    )

    assert len(result) == 2
    assert result["key"].tolist() == [1, 2]
    assert client.get_json.call_count == 2


def test_multiple_pages(api, client):
    """Retrieve all pages of a search."""

    client.get_json.side_effect = [
        {"count": 350},
        {
            "results": [{"key": i} for i in range(300)],
            "endOfRecords": False,
        },
        {
            "results": [{"key": i} for i in range(300, 350)],
            "endOfRecords": True,
        },
    ]

    result = api.fetch_daily_observations(
        TEST_DATE,
        TAXON_KEYS,
    )

    assert len(result) == 350
    assert client.get_json.call_count == 3

    calls = client.get_json.call_args_list

    assert calls[1].kwargs["params"]["offset"] == 0
    assert calls[2].kwargs["params"]["offset"] == 300


def test_search_limit_exceeded(api, client):
    """Reject searches exceeding the API limit."""

    client.get_json.return_value = {
        "count": 100_001,
    }

    with pytest.raises(GBIFSearchLimitError):
        api.fetch_daily_observations(
            TEST_DATE,
            TAXON_KEYS,
        )

    assert client.get_json.call_count == 1


def test_incomplete_search(api, client):
    """Reject an incomplete result."""

    client.get_json.side_effect = [
        {"count": 3},
        {
            "results": [{"key": 1}],
            "endOfRecords": True,
        },
    ]

    with pytest.raises(GBIFSearchResponseError):
        api.fetch_daily_observations(
            TEST_DATE,
            TAXON_KEYS,
        )


def test_unexpected_empty_page(api, client):
    """Reject an empty page before pagination ends."""

    client.get_json.side_effect = [
        {"count": 10},
        {
            "results": [],
            "endOfRecords": False,
        },
    ]

    with pytest.raises(GBIFSearchResponseError):
        api.fetch_daily_observations(
            TEST_DATE,
            TAXON_KEYS,
        )


def test_duplicate_occurrence_keys(api, client):
    """Reject duplicate GBIF occurrence keys."""

    client.get_json.side_effect = [
        {"count": 2},
        {
            "results": [
                {"key": 1},
                {"key": 1},
            ],
            "endOfRecords": True,
        },
    ]

    with pytest.raises(GBIFSearchResponseError):
        api.fetch_daily_observations(
            TEST_DATE,
            TAXON_KEYS,
        )
