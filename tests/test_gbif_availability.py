"""Unit tests for GBIF dataset availability."""

from datetime import date
from unittest.mock import Mock

import pytest
import requests

from best_bird_pipeline.extract.gbif_availability import (
    AVAILABILITY_COLUMNS,
    FACET_LIMIT,
    GBIFAvailabilityAPI,
    GBIFAvailabilityError,
)
from best_bird_pipeline.extract.gbif_client import GBIFClient

START_DATE = date(2025, 6, 1)
END_DATE = date(2025, 6, 30)

TAXON_KEYS = {
    "Grus grus": 1001,
    "Parus major": 1002,
}


@pytest.fixture
def client():
    return Mock(spec=GBIFClient)


@pytest.fixture
def availability_api(client):
    return GBIFAvailabilityAPI(client)


def make_response(count, dataset_counts):
    """Create a simulated GBIF facet response."""

    return {
        "count": count,
        "results": [],
        "facets": [
            {
                "field": "DATASET_KEY",
                "counts": dataset_counts,
            }
        ],
    }


def test_build_single_day_params(availability_api):
    params = availability_api.build_availability_params(
        START_DATE,
        START_DATE,
        TAXON_KEYS,
    )

    assert params["eventDate"] == "2025-06-01"
    assert params["country"] == "DE"
    assert params["hasCoordinate"] == "true"
    assert params["hasGeospatialIssue"] == "false"
    assert params["occurrenceStatus"] == "PRESENT"
    assert params["taxonKey"] == [1001, 1002]
    assert params["limit"] == 0
    assert params["facet"] == "datasetKey"
    assert params["facetLimit"] == FACET_LIMIT
    assert params["facetOffset"] == 0


def test_build_date_range_params(availability_api):
    params = availability_api.build_availability_params(
        START_DATE,
        END_DATE,
        TAXON_KEYS,
        facet_offset=100,
    )

    assert params["eventDate"] == "2025-06-01,2025-06-30"
    assert params["facetOffset"] == 100


def test_invalid_date_range(availability_api):
    with pytest.raises(ValueError, match="Start date"):
        availability_api.build_availability_params(
            END_DATE,
            START_DATE,
            TAXON_KEYS,
        )


def test_empty_taxon_keys(availability_api):
    with pytest.raises(ValueError, match="Taxon keys"):
        availability_api.build_availability_params(
            START_DATE,
            END_DATE,
            {},
        )


def test_negative_facet_offset(availability_api):
    with pytest.raises(ValueError, match="Facet offset"):
        availability_api.build_availability_params(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
            facet_offset=-1,
        )


def test_duplicate_taxon_keys(availability_api):
    params = availability_api.build_availability_params(
        START_DATE,
        END_DATE,
        {
            "Species A": 1002,
            "Species B": 1001,
            "Species C": 1002,
        },
    )

    assert params["taxonKey"] == [1001, 1002]


def test_fetch_availability(availability_api, client):
    client.get_json.return_value = make_response(
        350,
        [
            {"name": "dataset-1", "count": 250},
            {"name": "dataset-2", "count": 100},
        ],
    )

    result = availability_api.fetch_availability(
        START_DATE,
        END_DATE,
        TAXON_KEYS,
    )

    assert len(result) == 2
    assert result.columns.tolist() == AVAILABILITY_COLUMNS
    assert result["observation_count"].sum() == 350
    assert result["period_start"].eq(START_DATE).all()
    assert result["period_end"].eq(END_DATE).all()

    assert result.set_index("dataset_key")["observation_count"].to_dict() == {
        "dataset-1": 250,
        "dataset-2": 100,
    }

    client.get_json.assert_called_once_with(
        "occurrence/search",
        params=availability_api.build_availability_params(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
        ),
    )


@pytest.mark.parametrize(
    "response",
    [
        make_response(0, []),
        {"count": 0, "facets": []},
    ],
)
def test_empty_availability(
    availability_api,
    client,
    response,
):
    client.get_json.return_value = response

    result = availability_api.fetch_availability(
        START_DATE,
        END_DATE,
        TAXON_KEYS,
    )

    assert result.empty
    assert result.columns.tolist() == AVAILABILITY_COLUMNS


def test_missing_dataset_facet(availability_api, client):
    client.get_json.return_value = {
        "count": 100,
        "facets": [],
    }

    with pytest.raises(
        GBIFAvailabilityError,
        match="Dataset facet missing",
    ):
        availability_api.fetch_availability(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
        )


def test_facet_pagination(availability_api, client):
    first_page = [{"name": f"dataset-{i}", "count": 1} for i in range(FACET_LIMIT)]

    second_page = [{"name": "additional-dataset", "count": 5}]

    total_count = FACET_LIMIT + 5

    client.get_json.side_effect = [
        make_response(total_count, first_page),
        make_response(total_count, second_page),
    ]

    result = availability_api.fetch_availability(
        START_DATE,
        END_DATE,
        TAXON_KEYS,
    )

    assert len(result) == FACET_LIMIT + 1
    assert result["observation_count"].sum() == total_count
    assert result["dataset_key"].is_unique

    assert client.get_json.call_count == 2

    offsets = [
        call.kwargs["params"]["facetOffset"] for call in client.get_json.call_args_list
    ]

    assert offsets == [0, FACET_LIMIT]


def test_exact_facet_page_size(availability_api, client):
    first_page = [{"name": f"dataset-{i}", "count": 1} for i in range(FACET_LIMIT)]

    client.get_json.side_effect = [
        make_response(FACET_LIMIT, first_page),
        make_response(FACET_LIMIT, []),
    ]

    result = availability_api.fetch_availability(
        START_DATE,
        END_DATE,
        TAXON_KEYS,
    )

    assert len(result) == FACET_LIMIT
    assert client.get_json.call_count == 2


def test_total_count_changes(availability_api, client):
    first_page = [{"name": f"dataset-{i}", "count": 1} for i in range(FACET_LIMIT)]

    client.get_json.side_effect = [
        make_response(FACET_LIMIT + 1, first_page),
        make_response(
            FACET_LIMIT + 2,
            [{"name": "new-dataset", "count": 2}],
        ),
    ]

    with pytest.raises(
        GBIFAvailabilityError,
        match="Total occurrence count changed",
    ):
        availability_api.fetch_availability(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
        )


def test_duplicate_datasets(availability_api, client):
    client.get_json.return_value = make_response(
        100,
        [
            {"name": "dataset-1", "count": 50},
            {"name": "dataset-1", "count": 50},
        ],
    )

    with pytest.raises(
        GBIFAvailabilityError,
        match="Duplicate dataset",
    ):
        availability_api.fetch_availability(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
        )


@pytest.mark.parametrize(
    "invalid_count",
    [-1, 1.5, "100", None],
)
def test_invalid_dataset_count(
    availability_api,
    client,
    invalid_count,
):
    client.get_json.return_value = make_response(
        100,
        [
            {
                "name": "dataset-1",
                "count": invalid_count,
            }
        ],
    )

    with pytest.raises(
        GBIFAvailabilityError,
        match="Invalid count",
    ):
        availability_api.fetch_availability(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
        )


def test_incomplete_dataset_counts(availability_api, client):
    client.get_json.return_value = make_response(
        100,
        [{"name": "dataset-1", "count": 50}],
    )

    with pytest.raises(
        GBIFAvailabilityError,
        match="Expected 100 observations",
    ):
        availability_api.fetch_availability(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
        )


def test_http_error_is_propagated(availability_api, client):
    client.get_json.side_effect = requests.exceptions.HTTPError("Service unavailable")

    with pytest.raises(requests.exceptions.HTTPError):
        availability_api.fetch_availability(
            START_DATE,
            END_DATE,
            TAXON_KEYS,
        )
