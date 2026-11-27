"""Pipeline for monitoring GBIF dataset availability."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime

import pandas as pd

from best_bird_pipeline.extract.availability_schema import (
    AVAILABILITY_COUNTS_SCHEMA,
    AVAILABILITY_PERIODS_SCHEMA,
    Granularity,
    create_empty_dataframe,
    normalize_counts,
    normalize_periods,
)
from best_bird_pipeline.extract.gbif_api import (
    BASE_FILTERS,
    GBIFSearchAPI,
)
from best_bird_pipeline.extract.gbif_availability import (
    GBIFAvailabilityAPI,
)
from best_bird_pipeline.storage.s3 import S3Storage
from best_bird_pipeline.utils.monitoring_periods import (
    build_daily_periods,
    build_monthly_periods,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class MonitoringPlan:
    """Describe a planned availability monitoring run."""

    snapshot_date: date
    granularity: Granularity
    periods: tuple[tuple[date, date], ...]
    taxon_keys: dict[str, int]
    config_hash: str


@dataclass
class MonitoringSnapshot:
    """Contain the collected availability monitoring data."""

    plan: MonitoringPlan
    counts: pd.DataFrame
    periods: pd.DataFrame


class GBIFAvailabilityPipeline:
    """Collect and persist GBIF availability snapshots."""

    def __init__(
        self,
        search_api: GBIFSearchAPI,
        availability_api: GBIFAvailabilityAPI,
        storage: S3Storage,
        monitoring_prefix: str = "monitoring",
    ) -> None:
        self.search_api = search_api
        self.availability_api = availability_api
        self.storage = storage
        self.monitoring_prefix = monitoring_prefix.strip("/")

    @staticmethod
    def build_config_hash(
        taxon_keys: dict[str, int],
        granularity: Granularity,
        lookback_days: int,
        history_start: date,
    ) -> str:
        """Create a fingerprint of the monitoring configuration."""

        configuration = {
            "taxon_keys": sorted(set(taxon_keys.values())),
            "filters": BASE_FILTERS,
            "granularity": granularity,
            "schema_version": SCHEMA_VERSION,
            "date_filter": "eventDate",
            "require_complete_date": False,
        }

        if granularity == "daily":
            configuration["lookback_days"] = lookback_days

        elif granularity == "monthly":
            configuration["history_start"] = history_start.isoformat()

        else:
            raise ValueError("Invalid granularity.")

        serialized = json.dumps(
            configuration,
            sort_keys=True,
        )

        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def create_plan(
        self,
        scientific_names: list[str],
        granularity: Granularity,
        snapshot_date: date | None = None,
        lookback_days: int = 30,
        history_start: date = date(2025, 1, 1),
    ) -> MonitoringPlan:
        """Create an availability monitoring plan."""

        if not scientific_names:
            raise ValueError("Scientific names must not be empty.")

        today = datetime.now(UTC).date()

        if snapshot_date is None:
            snapshot_date = today

        if snapshot_date != today:
            raise ValueError("Snapshot date must be the current UTC date.")

        if granularity == "daily":
            periods = build_daily_periods(
                snapshot_date=snapshot_date,
                lookback_days=lookback_days,
            )

        elif granularity == "monthly":
            periods = build_monthly_periods(
                snapshot_date=snapshot_date,
                history_start=history_start,
            )

        else:
            raise ValueError("Invalid granularity.")

        if not periods:
            raise ValueError("No observation periods available.")

        taxon_keys = self.search_api.resolve_taxon_keys(scientific_names)

        config_hash = self.build_config_hash(
            taxon_keys=taxon_keys,
            granularity=granularity,
            lookback_days=lookback_days,
            history_start=history_start,
        )

        logger.info(
            "Created %s monitoring plan for %s with %d periods and %d taxa.",
            granularity,
            snapshot_date,
            len(periods),
            len(set(taxon_keys.values())),
        )

        return MonitoringPlan(
            snapshot_date=snapshot_date,
            granularity=granularity,
            periods=tuple(periods),
            taxon_keys=taxon_keys,
            config_hash=config_hash,
        )

    def collect_period(
        self,
        plan: MonitoringPlan,
        period_start: date,
        period_end: date,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Collect availability data for one observation period."""

        if (period_start, period_end) not in plan.periods:
            raise ValueError("Observation period is not part of the plan.")

        extracted_at = datetime.now(UTC)

        if extracted_at.date() != plan.snapshot_date:
            raise RuntimeError("Monitoring plan is no longer current.")

        raw_counts = self.availability_api.fetch_availability(
            start_date=period_start,
            end_date=period_end,
            taxon_keys=plan.taxon_keys,
        )

        metadata = {
            "snapshot_date": plan.snapshot_date,
            "extracted_at": extracted_at,
            "granularity": plan.granularity,
            "config_hash": plan.config_hash,
        }

        if raw_counts.empty:
            counts = create_empty_dataframe(AVAILABILITY_COUNTS_SCHEMA)

        else:
            counts = raw_counts.copy()

            for column, value in metadata.items():
                counts[column] = value

            counts = counts[AVAILABILITY_COUNTS_SCHEMA.names]

            counts = normalize_counts(counts)

        periods = pd.DataFrame(
            [
                {
                    **metadata,
                    "period_start": period_start,
                    "period_end": period_end,
                    "total_observation_count": int(counts["observation_count"].sum()),
                    "dataset_count": len(counts),
                }
            ]
        )

        periods = periods[AVAILABILITY_PERIODS_SCHEMA.names]

        periods = normalize_periods(periods)

        return counts, periods

    def collect_snapshot(
        self,
        plan: MonitoringPlan,
    ) -> MonitoringSnapshot:
        """Collect availability for all planned periods."""

        counts_frames = []
        periods_frames = []

        for index, (period_start, period_end) in enumerate(
            plan.periods,
            start=1,
        ):
            logger.info(
                "Collecting period %d/%d: %s to %s.",
                index,
                len(plan.periods),
                period_start,
                period_end,
            )

            counts, periods = self.collect_period(
                plan=plan,
                period_start=period_start,
                period_end=period_end,
            )

            if not counts.empty:
                counts_frames.append(counts)

            periods_frames.append(periods)

        if counts_frames:
            counts = pd.concat(
                counts_frames,
                ignore_index=True,
            )

            counts = normalize_counts(counts)

        else:
            counts = create_empty_dataframe(AVAILABILITY_COUNTS_SCHEMA)

        if periods_frames:
            periods = pd.concat(
                periods_frames,
                ignore_index=True,
            )

            periods = normalize_periods(periods)

        else:
            periods = create_empty_dataframe(AVAILABILITY_PERIODS_SCHEMA)

        logger.info(
            "Collected snapshot with %d dataset rows, %d periods and %d observations.",
            len(counts),
            len(periods),
            int(periods["total_observation_count"].sum()),
        )

        return MonitoringSnapshot(
            plan=plan,
            counts=counts,
            periods=periods,
        )

    @staticmethod
    def validate_snapshot(
        snapshot: MonitoringSnapshot,
    ) -> None:
        """Validate completeness and consistency of a snapshot."""

        plan = snapshot.plan

        counts = normalize_counts(snapshot.counts)
        periods = normalize_periods(snapshot.periods)

        # Validate snapshot metadata.
        for dataframe in (counts, periods):
            if not dataframe["snapshot_date"].eq(plan.snapshot_date).all():
                raise MonitoringValidationError("Unexpected snapshot date.")

            if not dataframe["granularity"].eq(plan.granularity).all():
                raise MonitoringValidationError("Unexpected granularity.")

            if not dataframe["config_hash"].eq(plan.config_hash).all():
                raise MonitoringValidationError("Unexpected configuration hash.")

        # Validate completeness of observation periods.
        expected_periods = set(plan.periods)

        actual_periods = set(
            periods[["period_start", "period_end"]].itertuples(index=False, name=None)
        )

        if expected_periods != actual_periods:
            raise MonitoringValidationError(
                "Collected periods do not match planned periods."
            )

        if len(periods) != len(plan.periods):
            raise MonitoringValidationError("Unexpected number of collected periods.")

        # Validate that all count rows belong to planned periods.
        count_periods = set(
            counts[["period_start", "period_end"]].itertuples(index=False, name=None)
        )

        if not count_periods.issubset(expected_periods):
            raise MonitoringValidationError(
                "Dataset counts contain unexpected periods."
            )

        # Validate consistency between both tables.
        aggregated_counts = counts.groupby(
            ["period_start", "period_end"],
            as_index=False,
        ).agg(
            actual_observation_count=(
                "observation_count",
                "sum",
            ),
            actual_dataset_count=(
                "dataset_key",
                "nunique",
            ),
        )

        comparison = periods.merge(
            aggregated_counts,
            on=["period_start", "period_end"],
            how="left",
            validate="one_to_one",
        )

        comparison["actual_observation_count"] = comparison[
            "actual_observation_count"
        ].fillna(0)

        comparison["actual_dataset_count"] = comparison["actual_dataset_count"].fillna(
            0
        )

        if (
            not comparison["total_observation_count"]
            .eq(comparison["actual_observation_count"])
            .all()
        ):
            raise MonitoringValidationError("Inconsistent observation counts.")

        if not comparison["dataset_count"].eq(comparison["actual_dataset_count"]).all():
            raise MonitoringValidationError("Inconsistent dataset counts.")

        logger.info(
            "Successfully validated snapshot for %s (%s).",
            plan.snapshot_date,
            plan.granularity,
        )

    def build_snapshot_keys(
        self,
        plan: MonitoringPlan,
    ) -> SnapshotKeys:
        """Build S3 keys for a monitoring snapshot."""

        snapshot_date = plan.snapshot_date

        prefix = (
            f"{self.monitoring_prefix}/"
            f"gbif/availability/"
            f"{plan.granularity}/"
            f"year={snapshot_date.year}/"
            f"month={snapshot_date.month:02d}/"
            f"snapshot_date={snapshot_date.isoformat()}/"
            f"config_hash={plan.config_hash}"
        )

        return SnapshotKeys(
            counts=f"{prefix}/counts.parquet",
            periods=f"{prefix}/periods.parquet",
            metadata=f"{prefix}/metadata.json",
        )

    def is_snapshot_complete(
        self,
        plan: MonitoringPlan,
    ) -> bool:
        """Check whether a snapshot was successfully persisted."""

        keys = self.build_snapshot_keys(plan)

        if not self.storage.object_exists(keys.metadata):
            return False

        metadata = self.storage.read_json(keys.metadata)

        expected_metadata = {
            "status": "success",
            "snapshot_date": plan.snapshot_date.isoformat(),
            "granularity": plan.granularity,
            "config_hash": plan.config_hash,
            "schema_version": SCHEMA_VERSION,
            "planned_periods": len(plan.periods),
            "collected_periods": len(plan.periods),
            "counts_key": keys.counts,
            "periods_key": keys.periods,
        }

        if any(metadata.get(key) != value for key, value in expected_metadata.items()):
            return False

        return self.storage.object_exists(keys.counts) and self.storage.object_exists(
            keys.periods
        )

    def build_snapshot_metadata(
        self,
        plan: MonitoringPlan,
        keys: SnapshotKeys,
    ) -> dict:
        """Build metadata for an availability monitoring run."""

        return {
            "status": "in_progress",
            "snapshot_date": plan.snapshot_date.isoformat(),
            "granularity": plan.granularity,
            "config_hash": plan.config_hash,
            "schema_version": SCHEMA_VERSION,
            "taxon_keys": plan.taxon_keys,
            "filters": BASE_FILTERS.copy(),
            "require_complete_date": False,
            "planned_periods": len(plan.periods),
            "period_start": min(start for start, _ in plan.periods).isoformat(),
            "period_end": max(end for _, end in plan.periods).isoformat(),
            "counts_key": keys.counts,
            "periods_key": keys.periods,
            "started_at": datetime.now(UTC).isoformat(),
        }

    @staticmethod
    def build_result(
        snapshot: MonitoringSnapshot,
        keys: SnapshotKeys,
    ) -> MonitoringResult:
        """Summarize a successfully collected snapshot."""

        plan = snapshot.plan

        return MonitoringResult(
            snapshot_date=plan.snapshot_date,
            granularity=plan.granularity,
            config_hash=plan.config_hash,
            planned_periods=len(plan.periods),
            collected_periods=len(snapshot.periods),
            dataset_rows=len(snapshot.counts),
            unique_datasets=int(snapshot.counts["dataset_key"].nunique()),
            total_observations=int(snapshot.periods["total_observation_count"].sum()),
            empty_periods=int(snapshot.periods["total_observation_count"].eq(0).sum()),
            counts_key=keys.counts,
            periods_key=keys.periods,
            metadata_key=keys.metadata,
        )

    def write_snapshot(
        self,
        snapshot: MonitoringSnapshot,
        keys: SnapshotKeys,
    ) -> None:
        """Persist validated monitoring data to S3."""

        self.validate_snapshot(snapshot)

        self.storage.write_parquet(
            dataframe=snapshot.counts,
            key=keys.counts,
            schema=AVAILABILITY_COUNTS_SCHEMA,
        )

        self.storage.write_parquet(
            dataframe=snapshot.periods,
            key=keys.periods,
            schema=AVAILABILITY_PERIODS_SCHEMA,
        )

        logger.info(
            "Persisted availability snapshot: %s.",
            snapshot.plan.snapshot_date,
        )

    def run(
        self,
        scientific_names: list[str],
        granularity: Granularity,
        snapshot_date: date | None = None,
        lookback_days: int = 30,
        history_start: date = date(2025, 1, 1),
        overwrite: bool = False,
    ) -> MonitoringResult:
        """Execute the availability monitoring pipeline."""

        plan = self.create_plan(
            scientific_names=scientific_names,
            granularity=granularity,
            snapshot_date=snapshot_date,
            lookback_days=lookback_days,
            history_start=history_start,
        )

        keys = self.build_snapshot_keys(plan)

        if not overwrite and self.is_snapshot_complete(plan):
            logger.info(
                "Skipping existing %s snapshot for %s.",
                plan.granularity,
                plan.snapshot_date,
            )

            return MonitoringResult(
                snapshot_date=plan.snapshot_date,
                granularity=plan.granularity,
                config_hash=plan.config_hash,
                planned_periods=len(plan.periods),
                skipped=True,
                counts_key=keys.counts,
                periods_key=keys.periods,
                metadata_key=keys.metadata,
            )

        metadata = self.build_snapshot_metadata(
            plan=plan,
            keys=keys,
        )

        try:
            self.storage.write_json(
                data=metadata,
                key=keys.metadata,
            )

            snapshot = self.collect_snapshot(plan)

            self.write_snapshot(
                snapshot=snapshot,
                keys=keys,
            )

            result = self.build_result(
                snapshot=snapshot,
                keys=keys,
            )

            completed_metadata = {
                **metadata,
                "status": "success",
                "completed_at": datetime.now(UTC).isoformat(),
                "collected_periods": result.collected_periods,
                "dataset_rows": result.dataset_rows,
                "unique_datasets": result.unique_datasets,
                "total_observations": result.total_observations,
                "empty_periods": result.empty_periods,
            }

            self.storage.write_json(
                data=completed_metadata,
                key=keys.metadata,
            )

        except Exception as exc:
            logger.exception(
                "Availability monitoring failed for %s.",
                plan.snapshot_date,
            )

            failed_metadata = {
                **metadata,
                "status": "failed",
                "failed_at": datetime.now(UTC).isoformat(),
                "error_type": type(exc).__name__,
            }

            try:
                self.storage.write_json(
                    data=failed_metadata,
                    key=keys.metadata,
                )

            except Exception:
                logger.exception("Failed to persist failure metadata.")

            raise

        logger.info(
            "Completed %s monitoring snapshot for %s.",
            plan.granularity,
            plan.snapshot_date,
        )

        return result


@dataclass(frozen=True)
class SnapshotKeys:
    """Contain S3 object keys for a monitoring snapshot."""

    counts: str
    periods: str
    metadata: str


@dataclass
class MonitoringResult:
    """Summarize an availability monitoring run."""

    snapshot_date: date
    granularity: Granularity
    config_hash: str
    planned_periods: int
    collected_periods: int = 0
    dataset_rows: int = 0
    unique_datasets: int = 0
    total_observations: int = 0
    empty_periods: int = 0
    skipped: bool = False
    counts_key: str | None = None
    periods_key: str | None = None
    metadata_key: str | None = None


class MonitoringValidationError(ValueError):
    """Raised when a monitoring snapshot is inconsistent."""
