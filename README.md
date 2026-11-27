# Birdwatching Data Platform -- Germany

A modular data engineering project designed to turn historical bird occurrence records into actionable insights for birdwatchers in Germany.

![Python](https://img.shields.io/badge/Python-3.13-blue) ![Storage](https://img.shields.io/badge/Storage-Amazon%20S3-orange) ![Format](https://img.shields.io/badge/Format-Parquet-blue) ![Tests](https://img.shields.io/badge/Tests-192%20passed-brightgreen) ![Coverage](https://img.shields.io/badge/Coverage-96.82%25-brightgreen)

> **Project status:** In development. The GBIF ingestion pipeline is implemented and tested. Automated incremental ingestion, weather enrichment, analytical models and the user-facing application are planned.

## Project overview

Bird occurrence data is widely available, but identifying promising locations and seasons for birdwatching requires combining, validating and aggregating large volumes of heterogeneous observations.

This project aims to build a reproducible data platform covering Germany, with historical data from 2015--2025 as the intended initial scope and subsequent incremental updates. The initial species configuration focuses on 12 bird species.

### Use cases

  -----------------------------------------------------------------------------------------------------------------------------------
  Use case                Question                                                Planned analytical approach
  ----------------------- ------------------------------------------------------- ---------------------------------------------------
  Find a Bird             Where and when can I observe a particular species?      Monthly spatial and seasonal observation patterns

  Explore a Region        Which species can I expect to see in a region?          Weekly species-level summaries by region

  Discover Hotspots       Which areas consistently exhibit high bird diversity?   Monthly species richness and evenness metrics
  -----------------------------------------------------------------------------------------------------------------------------------

Occurrence records reflect reported sightings, not systematic measurements of population size or detection probability. Analytical outputs will therefore be interpreted as observation-based indicators rather than unbiased estimates of abundance.

## Architecture

``` mermaid
flowchart TD
    A[GBIF Search API] --> C[GBIF ingestion pipeline]
    B[GBIF Batch Download API] --> C
    C --> D[Schema normalization and validation]
    D --> E[Amazon S3: daily Parquet and JSON metadata]
    E -.-> F[DuckDB]
    W[Open-Meteo] -.-> E
    F -.-> G[dbt staging and intermediate models]
    G -.-> H[Dimensions and facts]
    H -.-> I[Analytical data marts]
    I -.-> J[Streamlit application]
    K[Airflow] -.-> C
    K -.-> W
```

Solid arrows represent the implemented ingestion flow. Dashed arrows represent planned components or integrations.

### Technology stack

  --------------------------------------------------------------------------------------------------------
  Technology                Purpose                                                Status
  ------------------------- ------------------------------------------------------ -----------------------
  Python, uv                Application development and dependency management      Implemented

  Requests, Tenacity        API communication and retry handling                   Implemented

  pandas, PyArrow           Schema normalization and Parquet serialization         Implemented

  Amazon S3, boto3          Raw-layer object storage                               Implemented

  Terraform                 AWS infrastructure provisioning                        Implemented

  GitHub Actions OIDC       AWS authentication without long-lived CI access keys   Configured

  Pydantic                  Configuration validation                               Implemented

  pytest, Moto, Responses   Automated testing and service simulation               Implemented

  Ruff                      Linting and formatting                                 Configured

  Open-Meteo                Weather enrichment                                     Planned

  DuckDB, dbt               Analytical storage and transformations                 Planned

  Airflow                   Workflow orchestration                                 Planned

  Streamlit                 Interactive birdwatching explorer                      Planned
  --------------------------------------------------------------------------------------------------------

## GBIF ingestion

The ingestion pipeline supports two extraction strategies:

-   **Search API:** retrieves observations for individual days using pagination.
-   **Batch Download API:** retrieves observations for longer periods through asynchronous download requests, split into monthly intervals.

If a daily request exceeds the Search API retrieval limit, the pipeline falls back to the Batch Download API. Both extraction paths produce the same standardized schema.

### Extraction criteria

-   Country: Germany (`DE`)
-   Configurable species list, resolved to GBIF taxon keys
-   Coordinates available
-   No flagged geospatial issues
-   Occurrence status: `PRESENT`
-   Complete observation dates

### Schema normalization and validation

The two GBIF APIs expose different field sets and representations. A common 40-column PyArrow schema provides a consistent interface for downstream processing.

Normalization includes:

-   Harmonization of GBIF identifiers and issue fields
-   Consistent numeric, string, date and timestamp types
-   Standardized observer identifiers and issue lists
-   Derivation of observation dates from year, month and day
-   Extraction provenance and timestamps
-   Validation of required fields, unique GBIF IDs and requested date boundaries

Invalid schema conversions or inconsistent records cause the ingestion to fail explicitly. Missing optional values remain nullable. Additional analytical quality rules, such as coordinate uncertainty thresholds and spatial grid assignment, are planned for downstream transformations.

## Storage layout

Amazon S3 stores standardized source-level records as daily Parquet files. Analytical transformations will be stored separately in DuckDB rather than written back to the raw bucket.

``` text
s3://<bucket>/
└── raw/
    ├── gbif/
    │   └── year=2025/
    │       └── month=06/
    │           ├── 2025-06-29.parquet
    │           └── 2025-06-30.parquet
    └── metadata/
        └── gbif/
            └── year=2025/
                └── month=06/
                    ├── 2025-06-29.json
                    └── 2025-06-30.json
```

Each daily partition has a corresponding JSON metadata object containing its processing status, observation count, configuration fingerprint, extraction source, schema version and completion timestamp. Batch-derived partitions also retain their GBIF download key.

Days without observations are represented by empty Parquet files with the same schema and successful completion metadata.

The raw layer is standardized rather than a byte-for-byte archive of the original API responses.

### Idempotency and failure handling

A day is skipped when both its data and metadata objects exist, its status is successful and its configuration fingerprint and observation date match the current request.

The write sequence is:

1.  Write metadata with status `in_progress`.
2.  Write the daily Parquet file.
3.  Update metadata to status `success`.

Incomplete partitions are eligible for reprocessing on subsequent runs. An explicit overwrite option allows existing partitions to be refreshed. Configuration changes also invalidate previous completion markers when their fingerprints differ.

The HTTP client retries transient GET and download failures with backoff and supports `Retry-After`. Batch submission requests are not automatically retried to reduce the risk of duplicate download jobs.

## Project structure

``` text
best_bird_pipeline/
├── config/
│   ├── run_config.json
│   └── species.json
├── notebooks/
├── src/best_bird_pipeline/
│   ├── cli.py
│   ├── config.py
│   ├── extract/
│   │   ├── gbif_api.py
│   │   ├── gbif_batch.py
│   │   ├── gbif_client.py
│   │   └── gbif_schema.py
│   ├── pipelines/
│   │   └── ingest_gbif.py
│   ├── storage/
│   │   └── s3.py
│   └── utils/
│       ├── dates.py
│       └── logger.py
├── terraform/
├── tests/
│   └── integration/
├── .env.example
├── pyproject.toml
└── uv.lock
```

Selected files and directories are shown; exploratory and generated files are omitted.

## Getting started

### Prerequisites

-   Python 3.13 and [uv](https://docs.astral.sh/uv/)
-   An AWS account with access to a provisioned S3 bucket
-   AWS credentials available through the standard AWS credential provider chain
-   A GBIF account for authenticated batch downloads

### Installation

``` bash
git clone https://github.com/Lieser0711/best_bird_pipeline.git
cd best_bird_pipeline
uv sync
cp .env.example .env
```

Configure the local environment file with the appropriate values:

``` dotenv
AWS_REGION=eu-central-1
S3_BUCKET_NAME=your-bucket-name
S3_RAW_PREFIX=raw
GBIF_USERNAME=your-gbif-username
GBIF_PASSWORD=your-gbif-password
GBIF_EMAIL=your-email-address
```

Do not commit `.env` or AWS credentials. For local execution, configure an appropriate AWS profile or another supported credential provider. The bucket must exist before running ingestion.

### Run configuration

`config/run_config.json` defines an inclusive extraction period and overwrite behavior:

``` json
{
  "start_date": "2025-01-01",
  "end_date": "2025-01-31",
  "overwrite": false
}
```

`config/species.json` defines the species selection. For example, a minimal configuration is:

``` json
{
  "country": "DE",
  "species": [
    {"scientific_name": "Grus grus", "common_name": "Kranich"},
    {"scientific_name": "Parus major", "common_name": "Kohlmeise"}
  ]
}
```

### Running the pipeline

Use the default JSON configuration:

``` bash
uv run ingest-gbif
```

Run a single-day extraction using an isolated S3 prefix:

``` bash
uv run ingest-gbif --start-date 2025-06-15 --end-date 2025-06-15 --raw-prefix sandbox/cli_test
```

Run a multi-day batch extraction:

``` bash
uv run ingest-gbif --start-date 2025-06-01 --end-date 2025-06-07 --raw-prefix sandbox/cli_test
```

Refresh existing partitions:

``` bash
uv run ingest-gbif --start-date 2025-06-01 --end-date 2025-06-07 --raw-prefix sandbox/cli_test --overwrite
```

CLI arguments override the corresponding JSON configuration values. The run configuration file remains required. Use `uv run ingest-gbif --help` for available options.

## Testing and code quality

Latest reported local test results: **192 passing tests, 96.82% combined statement and branch coverage**, with an 80% minimum coverage requirement.

Unit tests cover configuration, date utilities, API clients, retry behavior, schema validation, storage, orchestration logic and CLI behavior. Integration tests exercise normalization, daily partitioning, Parquet round trips, empty days, month boundaries, reruns, overwrites and recovery from failed uploads using simulated S3 infrastructure and mocked GBIF responses.

``` bash
# Run all tests
uv run pytest

# Run integration tests only
uv run pytest -m integration

# Run tests with coverage
uv run pytest --cov --cov-report=term-missing

# Check linting and formatting
uv run ruff check .
uv run ruff format --check .
```

## Known limitations

-   GBIF records can be published or corrected long after the observation date. Automatic refresh and incremental scheduling are not yet implemented.
-   The current ingestion targets Germany and a configured subset of species.
-   Search and Batch API equivalence was investigated on sample data; it is not guaranteed for every extraction or concurrent source update.
-   Completion metadata supports recovery but does not provide atomic multi-object transactions or concurrency protection.
-   Automated integration tests do not verify live AWS permissions or live GBIF service availability.
-   Historical coverage, analytical bias correction and downstream data quality rules remain work in progress.

## Roadmap

-   [x] GBIF Search and Batch API ingestion
-   [x] Common schema and validation
-   [x] Partitioned S3 storage and completion metadata
-   [x] CLI, unit tests and integration tests
-   [ ] Historical backfill and automated incremental ingestion
-   [ ] Weather enrichment with Open-Meteo
-   [ ] Spatial assignment to a 10 × 10 km reference grid
-   [ ] DuckDB integration and dbt transformations
-   [ ] Species, regional and hotspot data marts
-   [ ] Airflow orchestration and automated CI checks
-   [ ] Streamlit birdwatching explorer

## Data sources and attribution

-   [GBIF](https://www.gbif.org/) --- bird occurrence records from contributing datasets.
-   [Open-Meteo](https://open-meteo.com/) --- planned weather data source.
-   [European Environment Agency](https://www.eea.europa.eu/) --- planned reference grid source.

GBIF occurrence records are subject to their respective dataset licenses. Retain source attribution and cite relevant GBIF download DOIs when publishing analyses. The source-data licenses are separate from any license applied to this project's code.
