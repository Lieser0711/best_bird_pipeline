"""Data monitoring dashboard."""

import streamlit as st
from components.monitoring.availability import (
    render_availability,
)
from components.monitoring.coverage import render_coverage
from components.monitoring.overview import render_overview
from components.monitoring.pipeline import (
    render_pipeline_status,
)
from components.monitoring.quality import render_quality
from services.monitoring.availability import (
    load_availability_snapshot,
    load_available_snapshots,
    load_dataset_reference,
)
from services.monitoring.ingestion import (
    load_ingestion_metadata,
)
from services.monitoring.quality import (
    load_fact_quality,
    load_grid_assignment_quality,
    load_monthly_quality,
    load_provider_quality,
    load_species_quality,
)
from services.monitoring.queries import (
    load_annual_coverage,
    load_grid_activity,
    load_monitoring_summary,
    load_monthly_coverage,
    load_species_annual_coverage,
    load_species_monthly_coverage,
)
from services.queries import load_species

st.set_page_config(
    page_title="Data Monitoring",
    page_icon="📊",
    layout="wide",
)

st.title("Data Monitoring")

st.markdown("Monitor data availability, data quality and pipeline health.")

# Monitoring controls
with st.sidebar:
    st.subheader("Monitoring controls")

    if st.button(
        "Refresh monitoring data",
        use_container_width=True,
    ):
        load_monitoring_summary.clear()
        load_annual_coverage.clear()
        load_monthly_coverage.clear()
        load_species_monthly_coverage.clear()
        load_species_annual_coverage.clear()
        load_grid_activity.clear()
        load_species.clear()
        load_fact_quality.clear()
        load_monthly_quality.clear()
        load_species_quality.clear()
        load_provider_quality.clear()
        load_grid_assignment_quality.clear()
        load_available_snapshots.clear()
        load_availability_snapshot.clear()
        load_dataset_reference.clear()
        load_ingestion_metadata.clear()

        st.rerun()

    st.caption("Monitoring queries are cached for five minutes.")


# Load monitoring data
try:
    summary = load_monitoring_summary()
    annual = load_annual_coverage()
    monthly = load_monthly_coverage()

    species = load_species()
    species_monthly = load_species_monthly_coverage()
    species_annual = load_species_annual_coverage()

except Exception as error:  # noqa: BLE001
    st.error("Could not load monitoring data.")
    st.exception(error)
    st.stop()


# Monitoring tabs
(
    overview_tab,
    coverage_tab,
    availability_tab,
    quality_tab,
    pipeline_tab,
) = st.tabs(
    [
        "Overview",
        "Data Coverage",
        "Source Availability",
        "Data Quality",
        "Pipeline Status",
    ]
)


with overview_tab:
    render_overview(
        summary=summary,
        annual=annual,
        monthly=monthly,
    )


with coverage_tab:
    render_coverage(
        monthly=monthly,
        species=species,
        species_monthly=species_monthly,
        species_annual=species_annual,
    )


with availability_tab:
    try:
        render_availability()

    except Exception as error:  # noqa: BLE001
        st.error(f"Could not load source availability: {error}")


with quality_tab:
    render_quality(annual=annual)


with pipeline_tab:
    render_pipeline_status()
