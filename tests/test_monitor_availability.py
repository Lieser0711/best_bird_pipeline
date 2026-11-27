"""Unit tests for the GBIF availability monitoring pipeline."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock, call

import pandas as pd
import pytest

from best_bird_pipeline.extract.availability_schema import (
    AVAILABILITY_COUNTS_SCHEMA,
    AVAILABILITY_PERIODS_SCHEMA,
    create_empty_dataframe,
)
from best_bird_pipeline.extract.gbif_api import GBIFSearchAPI
from best_bird_pipeline.extract.gbif_availability import (
    GBIFAvailabilityAPI,
)
from best_bird_pipeline.pipelines.monitor_availability import (
    SCHEMA_VERSION,
    GBIFAvailabilityPipeline,
    MonitoringPlan,
    MonitoringSnapshot,
    MonitoringValidationError,
)
from best_bird_pipeline.storage.s3 import S3Storage

SCIENTIFIC_NAMES = [
    "Turdus merula",
    "Parus major",
]

TAXON_KEYS = {
    "Turdus merula": 2490719,
    "Parus major": 2492326,
}

HISTORY_START = date(2025, 1, 1)


@pytest.fixture
def snapshot_date():
    return datetime.now(UTC).date()


@pytest.fixture
def pipeline():
    search_api = Mock(spec=GBIFSearchAPI)
    availability_api = Mock(spec=GBIFAvailabilityAPI)
    storage = Mock(spec=S3Storage)

    search_api.resolve_taxon_keys.return_value = TAXON_KEYS.copy()

    storage.object_exists.return_value = False

    return GBIFAvailabilityPipeline(
        search_api=search_api,
        availability_api=availability_api,
        storage=storage,
        monitoring_prefix="sandbox/monitoring_test",
    )


@pytest.fixture
def plan(pipeline, snapshot_date):
    return pipeline.create_plan(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        snapshot_date=snapshot_date,
        lookback_days=3,
    )


def build_api_response(
    period_start,
    period_end,
    dataset_counts,
):
    """Build a simulated GBIF availability response."""

    return pd.DataFrame(
        [
            {
                "period_start": period_start,
                "period_end": period_end,
                "dataset_key": dataset_key,
                "observation_count": count,
            }
            for dataset_key, count in dataset_counts.items()
        ],
        columns=[
            "period_start",
            "period_end",
            "dataset_key",
            "observation_count",
        ],
    )


@pytest.fixture
def api_responses(plan):
    return [
        build_api_response(
            *plan.periods[0],
            {"dataset-a": 100, "dataset-b": 50},
        ),
        build_api_response(
            *plan.periods[1],
            {"dataset-a": 200},
        ),
        build_api_response(
            *plan.periods[2],
            {},
        ),
    ]


@pytest.fixture
def snapshot(pipeline, plan, api_responses):
    pipeline.availability_api.fetch_availability.side_effect = api_responses

    return pipeline.collect_snapshot(plan)


def test_config_hash_is_deterministic(pipeline):
    kwargs = {
        "taxon_keys": TAXON_KEYS,
        "granularity": "daily",
        "lookback_days": 30,
        "history_start": HISTORY_START,
    }

    first = pipeline.build_config_hash(**kwargs)
    second = pipeline.build_config_hash(**kwargs)

    assert first == second
    assert len(first) == 64


def test_config_hash_ignores_species_order(pipeline):
    first = pipeline.build_config_hash(
        taxon_keys=TAXON_KEYS,
        granularity="daily",
        lookback_days=30,
        history_start=HISTORY_START,
    )

    second = pipeline.build_config_hash(
        taxon_keys=dict(reversed(list(TAXON_KEYS.items()))),
        granularity="daily",
        lookback_days=30,
        history_start=HISTORY_START,
    )

    assert first == second


def test_config_hash_changes_with_species(pipeline):
    first = pipeline.build_config_hash(
        taxon_keys=TAXON_KEYS,
        granularity="daily",
        lookback_days=30,
        history_start=HISTORY_START,
    )

    second = pipeline.build_config_hash(
        taxon_keys={"Turdus merula": 2490719},
        granularity="daily",
        lookback_days=30,
        history_start=HISTORY_START,
    )

    assert first != second


def test_config_hash_changes_with_lookback(pipeline):
    first = pipeline.build_config_hash(TAXON_KEYS, "daily", 30, HISTORY_START)

    second = pipeline.build_config_hash(TAXON_KEYS, "daily", 60, HISTORY_START)

    assert first != second


def test_config_hash_changes_with_history_start(pipeline):
    first = pipeline.build_config_hash(TAXON_KEYS, "monthly", 30, HISTORY_START)

    second = pipeline.build_config_hash(TAXON_KEYS, "monthly", 30, date(2015, 1, 1))

    assert first != second


def test_config_hash_changes_with_granularity(pipeline):
    daily = pipeline.build_config_hash(TAXON_KEYS, "daily", 30, HISTORY_START)

    monthly = pipeline.build_config_hash(TAXON_KEYS, "monthly", 30, HISTORY_START)

    assert daily != monthly


def test_daily_hash_ignores_history_start(pipeline):
    first = pipeline.build_config_hash(TAXON_KEYS, "daily", 30, HISTORY_START)

    second = pipeline.build_config_hash(TAXON_KEYS, "daily", 30, date(2015, 1, 1))

    assert first == second


def test_monthly_hash_ignores_lookback(pipeline):
    first = pipeline.build_config_hash(TAXON_KEYS, "monthly", 30, HISTORY_START)

    second = pipeline.build_config_hash(TAXON_KEYS, "monthly", 60, HISTORY_START)

    assert first == second


def test_config_hash_rejects_invalid_granularity(pipeline):
    with pytest.raises(ValueError, match="Invalid granularity"):
        pipeline.build_config_hash(TAXON_KEYS, "weekly", 30, HISTORY_START)


def test_create_daily_plan(pipeline, snapshot_date):
    plan = pipeline.create_plan(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        snapshot_date=snapshot_date,
        lookback_days=3,
    )

    assert isinstance(plan, MonitoringPlan)
    assert plan.snapshot_date == snapshot_date
    assert plan.granularity == "daily"
    assert len(plan.periods) == 3
    assert plan.taxon_keys == TAXON_KEYS

    assert plan.periods[-1] == (
        snapshot_date - timedelta(days=1),
        snapshot_date - timedelta(days=1),
    )

    pipeline.search_api.resolve_taxon_keys.assert_called_once_with(SCIENTIFIC_NAMES)


def test_create_monthly_plan(pipeline, snapshot_date):
    plan = pipeline.create_plan(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="monthly",
        snapshot_date=snapshot_date,
        history_start=HISTORY_START,
    )

    assert plan.granularity == "monthly"
    assert plan.periods[0] == (
        date(2025, 1, 1),
        date(2025, 1, 31),
    )

    assert plan.periods[-1][1] == (snapshot_date.replace(day=1) - timedelta(days=1))


def test_create_plan_defaults_to_today(pipeline, snapshot_date):
    plan = pipeline.create_plan(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
    )

    assert plan.snapshot_date == snapshot_date
    assert len(plan.periods) == 30


def test_create_plan_rejects_empty_species(pipeline):
    with pytest.raises(
        ValueError,
        match="Scientific names must not be empty",
    ):
        pipeline.create_plan(
            scientific_names=[],
            granularity="daily",
        )


@pytest.mark.parametrize("offset", [-1, 1])
def test_create_plan_rejects_non_current_date(pipeline, snapshot_date, offset):
    with pytest.raises(
        ValueError,
        match="Snapshot date must be the current UTC date",
    ):
        pipeline.create_plan(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="daily",
            snapshot_date=(snapshot_date + timedelta(days=offset)),
        )


def test_create_plan_rejects_invalid_granularity(pipeline):
    with pytest.raises(
        ValueError,
        match="Invalid granularity",
    ):
        pipeline.create_plan(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="weekly",
        )


def test_create_plan_rejects_empty_periods(pipeline, snapshot_date):
    with pytest.raises(
        ValueError,
        match="No observation periods available",
    ):
        pipeline.create_plan(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="monthly",
            history_start=snapshot_date.replace(day=1),
        )


def test_collect_period(pipeline, plan, api_responses):
    pipeline.availability_api.fetch_availability.return_value = api_responses[0]

    start, end = plan.periods[0]

    counts, periods = pipeline.collect_period(
        plan=plan,
        period_start=start,
        period_end=end,
    )

    assert len(counts) == 2
    assert len(periods) == 1

    assert counts["observation_count"].sum() == 150
    assert periods["total_observation_count"].iloc[0] == 150
    assert periods["dataset_count"].iloc[0] == 2

    assert counts["config_hash"].eq(plan.config_hash).all()
    assert counts["snapshot_date"].eq(plan.snapshot_date).all()

    pipeline.availability_api.fetch_availability.assert_called_once_with(
        start_date=start,
        end_date=end,
        taxon_keys=plan.taxon_keys,
    )


def test_collect_empty_period(pipeline, plan):
    start, end = plan.periods[0]

    pipeline.availability_api.fetch_availability.return_value = build_api_response(
        start, end, {}
    )

    counts, periods = pipeline.collect_period(
        plan=plan,
        period_start=start,
        period_end=end,
    )

    assert counts.empty
    assert counts.columns.tolist() == (AVAILABILITY_COUNTS_SCHEMA.names)

    assert len(periods) == 1
    assert periods["total_observation_count"].iloc[0] == 0
    assert periods["dataset_count"].iloc[0] == 0


def test_collect_unplanned_period(pipeline, plan):
    with pytest.raises(
        ValueError,
        match="Observation period is not part of the plan",
    ):
        pipeline.collect_period(
            plan=plan,
            period_start=date(2000, 1, 1),
            period_end=date(2000, 1, 1),
        )

    pipeline.availability_api.fetch_availability.assert_not_called()


def test_collect_period_rejects_outdated_plan(pipeline, plan):
    outdated_plan = replace(
        plan,
        snapshot_date=(plan.snapshot_date - timedelta(days=1)),
    )

    with pytest.raises(
        RuntimeError,
        match="Monitoring plan is no longer current",
    ):
        pipeline.collect_period(
            outdated_plan,
            *outdated_plan.periods[0],
        )

    pipeline.availability_api.fetch_availability.assert_not_called()


def test_collect_period_propagates_api_error(pipeline, plan):
    pipeline.availability_api.fetch_availability.side_effect = RuntimeError(
        "API unavailable"
    )

    with pytest.raises(
        RuntimeError,
        match="API unavailable",
    ):
        pipeline.collect_period(
            plan,
            *plan.periods[0],
        )


def test_collect_snapshot(pipeline, plan, api_responses):
    pipeline.availability_api.fetch_availability.side_effect = api_responses

    snapshot = pipeline.collect_snapshot(plan)

    assert isinstance(snapshot, MonitoringSnapshot)
    assert snapshot.plan == plan

    assert len(snapshot.counts) == 3
    assert len(snapshot.periods) == 3

    assert snapshot.counts["observation_count"].sum() == 350

    assert snapshot.periods["total_observation_count"].sum() == 350

    assert snapshot.periods["total_observation_count"].eq(0).sum() == 1

    expected_calls = [
        call(
            start_date=start,
            end_date=end,
            taxon_keys=plan.taxon_keys,
        )
        for start, end in plan.periods
    ]

    assert pipeline.availability_api.fetch_availability.call_args_list == expected_calls


def test_collect_snapshot_all_periods_empty(pipeline, plan):
    pipeline.availability_api.fetch_availability.side_effect = [
        build_api_response(start, end, {}) for start, end in plan.periods
    ]

    snapshot = pipeline.collect_snapshot(plan)

    assert snapshot.counts.empty
    assert len(snapshot.periods) == 3

    assert snapshot.periods["total_observation_count"].eq(0).all()
    assert snapshot.periods["dataset_count"].eq(0).all()

    pipeline.validate_snapshot(snapshot)


def test_collect_snapshot_stops_on_api_failure(pipeline, plan, api_responses):
    pipeline.availability_api.fetch_availability.side_effect = [
        api_responses[0],
        RuntimeError("API unavailable"),
        api_responses[2],
    ]

    with pytest.raises(
        RuntimeError,
        match="API unavailable",
    ):
        pipeline.collect_snapshot(plan)

    assert pipeline.availability_api.fetch_availability.call_count == 2


def test_validate_snapshot(pipeline, snapshot):
    pipeline.validate_snapshot(snapshot)


@pytest.mark.parametrize(
    ("column", "value", "error_message"),
    [
        (
            "config_hash",
            "wrong-hash",
            "Unexpected configuration hash",
        ),
        (
            "granularity",
            "monthly",
            "Unexpected granularity",
        ),
    ],
)
@pytest.mark.parametrize("table_name", ["counts", "periods"])
def test_validate_snapshot_rejects_wrong_metadata(
    pipeline,
    snapshot,
    column,
    value,
    error_message,
    table_name,
):
    dataframe = getattr(snapshot, table_name)
    dataframe[column] = value

    with pytest.raises(
        MonitoringValidationError,
        match=error_message,
    ):
        pipeline.validate_snapshot(snapshot)


def test_validate_snapshot_rejects_wrong_snapshot_date(pipeline, snapshot):
    snapshot.counts["snapshot_date"] = snapshot.plan.snapshot_date + timedelta(days=1)

    with pytest.raises(
        MonitoringValidationError,
        match="Unexpected snapshot date",
    ):
        pipeline.validate_snapshot(snapshot)


def test_validate_snapshot_rejects_missing_period(pipeline, snapshot):
    snapshot.periods = snapshot.periods.iloc[:-1].copy()

    with pytest.raises(
        MonitoringValidationError,
        match="Collected periods do not match planned periods",
    ):
        pipeline.validate_snapshot(snapshot)


def test_validate_snapshot_rejects_unexpected_count_period(pipeline, snapshot):
    unexpected_date = snapshot.plan.periods[0][0] - timedelta(days=1)

    snapshot.counts.loc[0, "period_start"] = unexpected_date
    snapshot.counts.loc[0, "period_end"] = unexpected_date

    with pytest.raises(
        MonitoringValidationError,
        match="Dataset counts contain unexpected periods",
    ):
        pipeline.validate_snapshot(snapshot)


def test_validate_snapshot_rejects_wrong_observation_count(pipeline, snapshot):
    snapshot.periods.loc[0, "total_observation_count"] += 100

    with pytest.raises(
        MonitoringValidationError,
        match="Inconsistent observation counts",
    ):
        pipeline.validate_snapshot(snapshot)


def test_validate_snapshot_rejects_wrong_dataset_count(pipeline, snapshot):
    snapshot.periods.loc[0, "dataset_count"] += 1

    with pytest.raises(
        MonitoringValidationError,
        match="Inconsistent dataset counts",
    ):
        pipeline.validate_snapshot(snapshot)


def test_validate_snapshot_checks_each_period(pipeline, snapshot):
    original_total = snapshot.periods["total_observation_count"].sum()

    snapshot.periods.loc[0, "total_observation_count"] += 50

    snapshot.periods.loc[1, "total_observation_count"] -= 50

    assert snapshot.periods["total_observation_count"].sum() == original_total

    with pytest.raises(
        MonitoringValidationError,
        match="Inconsistent observation counts",
    ):
        pipeline.validate_snapshot(snapshot)


def test_validate_snapshot_rejects_missing_counts(pipeline, snapshot):
    snapshot.counts = create_empty_dataframe(AVAILABILITY_COUNTS_SCHEMA)

    with pytest.raises(
        MonitoringValidationError,
        match="Inconsistent observation counts",
    ):
        pipeline.validate_snapshot(snapshot)


def test_build_snapshot_keys(pipeline, plan):
    keys = pipeline.build_snapshot_keys(plan)

    day = plan.snapshot_date

    expected_prefix = (
        "sandbox/monitoring_test/"
        "gbif/availability/daily/"
        f"year={day.year}/"
        f"month={day.month:02d}/"
        f"snapshot_date={day.isoformat()}/"
        f"config_hash={plan.config_hash}"
    )

    assert keys.counts == (f"{expected_prefix}/counts.parquet")

    assert keys.periods == (f"{expected_prefix}/periods.parquet")

    assert keys.metadata == (f"{expected_prefix}/metadata.json")


def test_build_monthly_snapshot_keys(pipeline):
    plan = pipeline.create_plan(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="monthly",
        history_start=HISTORY_START,
    )

    keys = pipeline.build_snapshot_keys(plan)

    assert "/availability/monthly/" in keys.counts


def test_build_snapshot_metadata(pipeline, plan):
    keys = pipeline.build_snapshot_keys(plan)

    metadata = pipeline.build_snapshot_metadata(
        plan=plan,
        keys=keys,
    )

    assert metadata["status"] == "in_progress"
    assert metadata["snapshot_date"] == (plan.snapshot_date.isoformat())
    assert metadata["granularity"] == "daily"
    assert metadata["config_hash"] == plan.config_hash
    assert metadata["schema_version"] == SCHEMA_VERSION
    assert metadata["planned_periods"] == 3
    assert metadata["taxon_keys"] == TAXON_KEYS
    assert metadata["require_complete_date"] is False
    assert metadata["counts_key"] == keys.counts
    assert metadata["periods_key"] == keys.periods

    assert metadata["period_start"] == (plan.periods[0][0].isoformat())

    assert metadata["period_end"] == (plan.periods[-1][1].isoformat())

    assert "started_at" in metadata


def test_build_result(pipeline, snapshot):
    keys = pipeline.build_snapshot_keys(snapshot.plan)

    result = pipeline.build_result(
        snapshot=snapshot,
        keys=keys,
    )

    assert result.planned_periods == 3
    assert result.collected_periods == 3
    assert result.dataset_rows == 3
    assert result.unique_datasets == 2
    assert result.total_observations == 350
    assert result.empty_periods == 1
    assert result.skipped is False

    assert result.counts_key == keys.counts
    assert result.periods_key == keys.periods
    assert result.metadata_key == keys.metadata


@pytest.fixture
def successful_metadata(pipeline, plan):
    keys = pipeline.build_snapshot_keys(plan)

    metadata = pipeline.build_snapshot_metadata(
        plan=plan,
        keys=keys,
    )

    return {
        **metadata,
        "status": "success",
        "collected_periods": len(plan.periods),
    }


def test_snapshot_incomplete_without_metadata(pipeline, plan):
    pipeline.storage.object_exists.return_value = False

    assert not pipeline.is_snapshot_complete(plan)

    pipeline.storage.read_json.assert_not_called()


def test_snapshot_complete(pipeline, plan, successful_metadata):
    pipeline.storage.object_exists.return_value = True

    pipeline.storage.read_json.return_value = successful_metadata

    assert pipeline.is_snapshot_complete(plan)


@pytest.mark.parametrize(
    "status",
    ["in_progress", "failed", "unknown"],
)
def test_snapshot_incomplete_with_invalid_status(
    pipeline, plan, successful_metadata, status
):
    pipeline.storage.object_exists.return_value = True

    successful_metadata["status"] = status

    pipeline.storage.read_json.return_value = successful_metadata

    assert not pipeline.is_snapshot_complete(plan)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("config_hash", "wrong-hash"),
        ("snapshot_date", "2000-01-01"),
        ("granularity", "monthly"),
        ("schema_version", -1),
        ("planned_periods", 99),
        ("collected_periods", 1),
        ("counts_key", "wrong-counts-key"),
        ("periods_key", "wrong-periods-key"),
    ],
)
def test_snapshot_incomplete_with_wrong_metadata(
    pipeline,
    plan,
    successful_metadata,
    field,
    value,
):
    pipeline.storage.object_exists.return_value = True

    successful_metadata[field] = value

    pipeline.storage.read_json.return_value = successful_metadata

    assert not pipeline.is_snapshot_complete(plan)


@pytest.mark.parametrize(
    "missing_file",
    ["counts", "periods"],
)
def test_snapshot_incomplete_with_missing_parquet(
    pipeline,
    plan,
    successful_metadata,
    missing_file,
):
    keys = pipeline.build_snapshot_keys(plan)

    missing_key = getattr(keys, missing_file)

    pipeline.storage.object_exists.side_effect = lambda key: key != missing_key

    pipeline.storage.read_json.return_value = successful_metadata

    assert not pipeline.is_snapshot_complete(plan)


def test_write_snapshot(pipeline, snapshot):
    keys = pipeline.build_snapshot_keys(snapshot.plan)

    pipeline.write_snapshot(
        snapshot=snapshot,
        keys=keys,
    )

    assert pipeline.storage.write_parquet.call_count == 2

    first_call, second_call = pipeline.storage.write_parquet.call_args_list

    assert first_call.kwargs["key"] == keys.counts

    assert first_call.kwargs["schema"] == AVAILABILITY_COUNTS_SCHEMA

    pd.testing.assert_frame_equal(
        first_call.kwargs["dataframe"],
        snapshot.counts,
    )

    assert second_call.kwargs["key"] == keys.periods

    assert second_call.kwargs["schema"] == AVAILABILITY_PERIODS_SCHEMA

    pd.testing.assert_frame_equal(
        second_call.kwargs["dataframe"],
        snapshot.periods,
    )


def test_write_snapshot_rejects_invalid_data(pipeline, snapshot):
    keys = pipeline.build_snapshot_keys(snapshot.plan)

    snapshot.periods.loc[0, "total_observation_count"] += 100

    with pytest.raises(MonitoringValidationError):
        pipeline.write_snapshot(
            snapshot=snapshot,
            keys=keys,
        )

    pipeline.storage.write_parquet.assert_not_called()


def test_run_success(pipeline, api_responses):
    pipeline.availability_api.fetch_availability.side_effect = api_responses

    result = pipeline.run(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        lookback_days=3,
    )

    assert result.skipped is False
    assert result.collected_periods == 3
    assert result.total_observations == 350
    assert result.empty_periods == 1

    assert pipeline.storage.write_parquet.call_count == 2
    assert pipeline.storage.write_json.call_count == 2

    metadata_calls = pipeline.storage.write_json.call_args_list

    initial_metadata = metadata_calls[0].kwargs["data"]
    final_metadata = metadata_calls[1].kwargs["data"]

    assert initial_metadata["status"] == "in_progress"
    assert final_metadata["status"] == "success"
    assert final_metadata["total_observations"] == 350
    assert final_metadata["collected_periods"] == 3
    assert final_metadata["empty_periods"] == 1
    assert "completed_at" in final_metadata


def test_run_skips_existing_snapshot(pipeline, successful_metadata):
    pipeline.storage.object_exists.return_value = True

    pipeline.storage.read_json.return_value = successful_metadata

    result = pipeline.run(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        lookback_days=3,
        overwrite=False,
    )

    assert result.skipped is True
    assert result.planned_periods == 3

    pipeline.availability_api.fetch_availability.assert_not_called()
    pipeline.storage.write_parquet.assert_not_called()
    pipeline.storage.write_json.assert_not_called()


def test_run_overwrites_existing_snapshot(pipeline, api_responses, successful_metadata):
    pipeline.storage.object_exists.return_value = True

    pipeline.storage.read_json.return_value = successful_metadata

    pipeline.availability_api.fetch_availability.side_effect = api_responses

    result = pipeline.run(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        lookback_days=3,
        overwrite=True,
    )

    assert result.skipped is False
    assert result.collected_periods == 3

    assert pipeline.availability_api.fetch_availability.call_count == 3

    assert pipeline.storage.write_parquet.call_count == 2

    pipeline.storage.object_exists.assert_not_called()


def test_run_retries_failed_snapshot(pipeline, api_responses, successful_metadata):
    pipeline.storage.object_exists.return_value = True

    successful_metadata["status"] = "failed"

    pipeline.storage.read_json.return_value = successful_metadata

    pipeline.availability_api.fetch_availability.side_effect = api_responses

    result = pipeline.run(
        scientific_names=SCIENTIFIC_NAMES,
        granularity="daily",
        lookback_days=3,
        overwrite=False,
    )

    assert result.skipped is False
    assert result.collected_periods == 3

    final_metadata = pipeline.storage.write_json.call_args.kwargs["data"]

    assert final_metadata["status"] == "success"


def test_run_handles_api_failure(pipeline):
    pipeline.availability_api.fetch_availability.side_effect = RuntimeError(
        "API unavailable"
    )

    with pytest.raises(
        RuntimeError,
        match="API unavailable",
    ):
        pipeline.run(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="daily",
            lookback_days=3,
        )

    pipeline.storage.write_parquet.assert_not_called()

    assert pipeline.storage.write_json.call_count == 2

    final_metadata = pipeline.storage.write_json.call_args.kwargs["data"]

    assert final_metadata["status"] == "failed"
    assert final_metadata["error_type"] == "RuntimeError"
    assert "failed_at" in final_metadata
    assert "completed_at" not in final_metadata


def test_run_handles_validation_failure(pipeline, api_responses, monkeypatch):
    pipeline.availability_api.fetch_availability.side_effect = api_responses

    validation_mock = Mock(side_effect=MonitoringValidationError("Invalid snapshot"))

    monkeypatch.setattr(
        pipeline,
        "validate_snapshot",
        validation_mock,
    )

    with pytest.raises(
        MonitoringValidationError,
        match="Invalid snapshot",
    ):
        pipeline.run(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="daily",
            lookback_days=3,
        )

    pipeline.storage.write_parquet.assert_not_called()

    final_metadata = pipeline.storage.write_json.call_args.kwargs["data"]

    assert final_metadata["status"] == "failed"

    assert final_metadata["error_type"] == "MonitoringValidationError"


@pytest.mark.parametrize("failed_upload", [1, 2])
def test_run_handles_parquet_upload_failure(pipeline, api_responses, failed_upload):
    pipeline.availability_api.fetch_availability.side_effect = api_responses

    if failed_upload == 1:
        pipeline.storage.write_parquet.side_effect = OSError("S3 upload failed")

    else:
        pipeline.storage.write_parquet.side_effect = [
            None,
            OSError("S3 upload failed"),
        ]

    with pytest.raises(
        OSError,
        match="S3 upload failed",
    ):
        pipeline.run(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="daily",
            lookback_days=3,
        )

    assert pipeline.storage.write_parquet.call_count == failed_upload

    final_metadata = pipeline.storage.write_json.call_args.kwargs["data"]

    assert final_metadata["status"] == "failed"
    assert final_metadata["error_type"] == "OSError"


def test_run_handles_success_metadata_failure(pipeline, api_responses):
    pipeline.availability_api.fetch_availability.side_effect = api_responses

    pipeline.storage.write_json.side_effect = [
        None,
        OSError("Metadata upload failed"),
        None,
    ]

    with pytest.raises(
        OSError,
        match="Metadata upload failed",
    ):
        pipeline.run(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="daily",
            lookback_days=3,
        )

    assert pipeline.storage.write_parquet.call_count == 2
    assert pipeline.storage.write_json.call_count == 3

    final_metadata = pipeline.storage.write_json.call_args.kwargs["data"]

    assert final_metadata["status"] == "failed"


def test_run_handles_initial_metadata_failure(pipeline):
    pipeline.storage.write_json.side_effect = [
        OSError("Initial metadata upload failed"),
        None,
    ]

    with pytest.raises(
        OSError,
        match="Initial metadata upload failed",
    ):
        pipeline.run(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="daily",
            lookback_days=3,
        )

    pipeline.availability_api.fetch_availability.assert_not_called()
    pipeline.storage.write_parquet.assert_not_called()

    final_metadata = pipeline.storage.write_json.call_args.kwargs["data"]

    assert final_metadata["status"] == "failed"


def test_run_preserves_original_error(pipeline, caplog):
    pipeline.availability_api.fetch_availability.side_effect = RuntimeError(
        "Original API error"
    )

    pipeline.storage.write_json.side_effect = [
        None,
        OSError("Cannot write failure metadata"),
    ]

    with pytest.raises(
        RuntimeError,
        match="Original API error",
    ):
        pipeline.run(
            scientific_names=SCIENTIFIC_NAMES,
            granularity="daily",
            lookback_days=3,
        )

    assert "Failed to persist failure metadata" in caplog.text
