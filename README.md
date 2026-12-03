# Birdwatching Data Platform — Germany

A modular data engineering project designed to turn historical bird occurrence records into actionable insights for birdwatchers in Germany.

![Python](https://img.shields.io/badge/Python-3.13-blue) ![Storage](https://img.shields.io/badge/Storage-Amazon%20S3-orange) ![Format](https://img.shields.io/badge/Format-Parquet-blue) ![DuckDB](https://img.shields.io/badge/Database-DuckDB-yellow) ![dbt](https://img.shields.io/badge/Transformations-dbt-orange) ![dbt validation](https://img.shields.io/badge/dbt%20MVP%20tests-151%20passed-brightgreen)

> **Project status:** End-to-end MVP implemented and validated for June 2025 and 12 selected bird species. GBIF ingestion, availability monitoring, historical weather ingestion, spatial assignment, dbt transformations and the Find a Bird mart are operational. Historical backfill, automated refresh and additional use cases remain in development.

## Project overview

Bird occurrence data is widely available, but identifying promising locations and seasons for birdwatching requires combining, validating and aggregating large volumes of heterogeneous observations.

This project aims to build a reproducible data platform covering Germany, with historical data from 2015–2025 as the intended initial scope and subsequent incremental updates. The current MVP focuses on 12 bird species.

### Use cases

| Use case | Question | Analytical approach | Status |
|---|---|---|---|
| Find a Bird | Where and when can I observe a particular species? | Monthly spatial observation patterns | MVP implemented |
| Explore a Region | Which species can I expect to see in a region? | Weekly species-level summaries by region | Planned |
| Discover Hotspots | Which areas consistently exhibit high bird diversity? | Monthly species richness and evenness metrics | Planned |

Occurrence records reflect reported sightings, not systematic measurements of population size or detection probability. Analytical outputs are observation-based indicators rather than unbiased estimates of abundance. Relative metrics refer to the selected species, not all birds in Germany. The current monthly mart covers one year-month; multi-year seasonal recommendations require the historical backfill.

## Architecture

```mermaid
flowchart TD
    GBIF[GBIF Search and Batch APIs] --> GI[Python GBIF ingestion]
    GBIF --> MON[Availability monitoring]
    OM[Open-Meteo Archive API] --> WI[Python weather ingestion]
    EEA[EEA reference grid] --> REF[Local reference Parquet]
    TAX[GBIF species reference] --> REF
    GA[GitHub Actions] --> MON
    subgraph S3[Amazon S3]
        RAW[GBIF daily Parquet and metadata]
        WRAW[Weather grid-month Parquet and metadata]
        SNAP[Availability snapshots]
    end
    GI --> RAW
    WI --> WRAW
    MON --> SNAP
    subgraph DB[DuckDB / dbt]
        STG[GBIF staging and quality classification]
        RSTG[Reference staging]
        WSTG[Weather staging]
        DIM[Species, date and grid dimensions]
        FACT[Observation fact]
        WF[Daily weather fact]
        INT[Daily intermediate aggregations]
        MART[Find a Bird mart]
        NEXT[Regional and hotspot marts - planned]
        STG --> FACT
        RSTG --> DIM
        DIM --> FACT
        DIM --> WF
        WSTG --> WF
        FACT --> INT --> MART
        DIM --> MART
        INT -.-> NEXT
    end
    RAW --> STG
    REF --> RSTG
    WRAW --> WSTG
    INT -->|Weather target grids| WI
    MART --> NB[Analytical notebook]
    MART -.-> APP[Streamlit - planned]
    AIR[Airflow - planned] -.-> GI
    AIR -.-> WI
    AIR -.-> STG
```

Solid arrows represent implemented flows; dashed arrows represent planned integrations. Weather ingestion depends on processed observation activity, so the observation models must be available before selecting weather target grids. Weather is available in the core model but is not yet used by the analytical mart.

### Technology stack

| Technology | Purpose | Status |
|---|---|---|
| Python, uv | Application development and dependency management | Implemented |
| Requests, Tenacity | API communication and retry handling | Implemented |
| pandas, PyArrow | Schema normalization and Parquet serialization | Implemented |
| Amazon S3, boto3 | Raw and monitoring object storage | Implemented |
| Terraform | AWS infrastructure provisioning | Implemented |
| GitHub Actions, OIDC | CI, scheduled monitoring and AWS authentication | Implemented |
| Pydantic | Configuration validation | Implemented |
| pytest, Moto, Responses | Automated testing and service simulation | Implemented |
| Ruff | Linting and formatting | Configured |
| Open-Meteo | Historical weather ingestion | MVP implemented |
| DuckDB, spatial extension | Analytical storage and spatial joins | Implemented |
| dbt | SQL transformations and data tests | MVP implemented |
| Airflow | Workflow orchestration | Planned |
| Streamlit | Interactive birdwatching explorer | Planned |

## GBIF ingestion

The ingestion pipeline supports two extraction strategies:

- **Search API:** retrieves observations for individual days using pagination.
- **Batch Download API:** retrieves observations for longer periods through asynchronous download requests, split into monthly intervals.

If a daily request exceeds the Search API retrieval limit, the pipeline falls back to the Batch Download API. Both extraction paths produce the same standardized schema.

### Extraction criteria

- Country: Germany (`DE`)
- Configurable species list, resolved to GBIF taxon keys
- Coordinates available
- No flagged geospatial issues
- Occurrence status: `PRESENT`
- Complete observation dates

### Schema normalization and validation

The two GBIF APIs expose different field sets and representations. A common 40-column PyArrow schema provides a consistent interface for downstream processing.

Normalization includes:

- Harmonization of GBIF identifiers and issue fields
- Consistent numeric, string, date and timestamp types
- Standardized observer identifiers and issue lists
- Derivation of observation dates from year, month and day
- Extraction provenance and timestamps
- Validation of required fields, unique GBIF IDs and requested date boundaries

Invalid schema conversions or inconsistent records cause ingestion to fail explicitly. Missing optional values remain nullable. Downstream dbt models classify invalid coordinates, excessive coordinate uncertainty (above 10 km), missing required values and duplicate IDs. Negative individual counts are flagged and converted to null rather than treated as zero. Rejected observations remain available in a dedicated staging view.

## GBIF availability monitoring

GBIF observations can be published or reinterpreted long after their observation dates. Dataset-level counts from the Search API are collected as dated snapshots to investigate changes in availability.

- Daily monitoring covers the previous 30 completed days and runs automatically through GitHub Actions.
- Monthly monitoring is implemented for completed historical months; scheduled monthly deployment is pending.
- Snapshots contain dataset-level counts, period totals and completion metadata, including explicit zero-count periods.
- Monitoring counts may include records with incomplete observation dates and are not necessarily identical to ingestion counts.

`lastInterpreted` is not a reliable first-publication timestamp. Monitoring supports future refresh decisions but does not yet trigger automatic backfills or detect all record-level changes.

## Weather ingestion

Historical daily weather data is retrieved from the Open-Meteo Archive API using ERA5 and the `Europe/Berlin` timezone. For each requested complete month, target grid cells are selected from processed bird observation activity. All calendar days are retrieved for each selected grid, including days without observations.

| Variable | Unit |
|---|---|
| `temperature_2m_mean` | °C |
| `precipitation_sum` | mm |
| `wind_speed_10m_max` | km/h |

Requests are batched and paced using configurable settings. Responses are validated for location, units, dates and grid-day uniqueness. Missing measurements remain nullable. Requested and returned coordinates are retained because weather model resolution differs from the EEA grid resolution.

## Storage layout

Amazon S3 stores standardized source-level records and monitoring snapshots. Analytical transformations are stored locally in DuckDB rather than written back to S3.

```text
s3://<bucket>/
├── raw/
│   ├── gbif/year=2025/month=06/
│   │   ├── 2025-06-29.parquet
│   │   └── 2025-06-30.parquet
│   ├── weather/year=2025/month=06/
│   │   └── <grid_id>.parquet
│   └── metadata/
│       ├── gbif/year=2025/month=06/<date>.json
│       └── weather/year=2025/month=06/<grid_id>.json
└── monitoring/gbif/availability/
    └── <granularity>/year=YYYY/month=MM/
        └── snapshot_date=YYYY-MM-DD/config_hash=<hash>/
            ├── counts.parquet
            ├── periods.parquet
            └── metadata.json
```

GBIF files are partitioned by observation day within year and month prefixes. Weather files are partitioned by grid cell and month. Each raw data partition has corresponding JSON metadata containing its processing status, configuration fingerprint, row count, schema version and completion timestamp. GBIF metadata also retains the extraction source and, for batch-derived partitions, the download key.

Days without GBIF observations are represented by empty Parquet files with the same schema and successful completion metadata. The raw layer is standardized rather than a byte-for-byte archive of the original API responses.

Local reference files and the analytical database are stored separately:

```text
data/
├── reference/
│   ├── eea/eea_grid_10km_de.parquet
│   └── gbif/species_reference.parquet
└── birdwatching.duckdb
```

### Idempotency and failure handling

A GBIF day is skipped when both data and metadata objects exist, its status is successful and its configuration fingerprint and observation date match the current request. Weather ingestion uses a corresponding grid-month completion check.

The raw partition write sequence is:

1. Write metadata with status `in_progress`.
2. Write the Parquet file.
3. Update metadata to status `success`.

Incomplete partitions are eligible for reprocessing. Explicit overwrite options allow existing partitions to be refreshed. Configuration changes invalidate previous completion markers when their fingerprints differ.

The HTTP clients retry transient GET failures with backoff and support `Retry-After`. GBIF file downloads also support retries. Batch submission requests are not automatically retried to reduce the risk of duplicate download jobs.

## Analytical data model

The dbt project uses staging, core, intermediate and mart layers. The core is a fact constellation with shared date and grid dimensions. The EEA 10 × 10 km grid is prepared locally in EPSG:3035. Observations are projected into this CRS and assigned using spatial coverage; unmatched observations are retained in the fact with a null grid key. Boundary matches are resolved deterministically by grid ID.

```mermaid
erDiagram
    DIM_SPECIES ||--o{ FACT_OBSERVATION : species_key
    DIM_DATE ||--o{ FACT_OBSERVATION : date_id
    DIM_GRID o|--o{ FACT_OBSERVATION : grid_id
    DIM_DATE ||--o{ FACT_WEATHER_DAILY : date_id
    DIM_GRID ||--o{ FACT_WEATHER_DAILY : grid_id
    DIM_SPECIES {
        BIGINT species_key PK
        VARCHAR scientific_name
        VARCHAR common_name_de
    }
    DIM_DATE {
        INTEGER date_id PK
        DATE date
        DATE month_start
        VARCHAR year_week
    }
    DIM_GRID {
        VARCHAR grid_id PK
        GEOMETRY geometry
        DOUBLE centroid_latitude
        DOUBLE centroid_longitude
    }
    FACT_OBSERVATION {
        VARCHAR gbif_id PK
        BIGINT species_key FK
        INTEGER date_id FK
        VARCHAR grid_id FK
        BIGINT individual_count
        VARCHAR dataset_key
        VARCHAR grid_assignment_status
    }
    FACT_WEATHER_DAILY {
        VARCHAR grid_id PK, FK
        INTEGER date_id PK, FK
        DOUBLE temperature_mean_c
        DOUBLE precipitation_sum_mm
        DOUBLE wind_speed_max_kmh
    }
```

The diagram shows selected columns and logical keys; dbt tests validate key integrity rather than necessarily enforcing physical database constraints.

| Model | Grain | Logical key |
|---|---|---|
| `dim_species` | Species | `species_key` |
| `dim_date` | Calendar day | `date_id` |
| `dim_grid` | Grid cell | `grid_id` |
| `fact_observation` | GBIF occurrence | `gbif_id` |
| `fact_weather_daily` | Grid cell and day | `grid_id`, `date_id` |
| `int_species_grid_daily` | Species, grid cell and day | `species_key`, `grid_id`, `date_id` |
| `int_observation_activity_daily` | Grid cell and day | `grid_id`, `date_id` |
| `mart_find_bird` | Species, grid cell and year-month | `species_key`, `grid_id`, `month_start` |

### Find a Bird mart

Daily intermediate models provide reusable species-level counts and total observation activity. The monthly mart includes observation counts, reported individual counts, mean individual count, count coverage, relative observation and individual shares, observation days and active-day detection share. Only observations assigned to a grid contribute to spatial aggregations. The mart contains species-grid-month combinations with at least one observation; absence of a row is not evidence of species absence.

## Incremental processing and MVP validation

The GBIF staging and observation fact models use date-based replacement: a dbt pre-hook deletes rows for the selected observation-date window, and the incremental append strategy inserts the newly processed records. Explicit source paths restrict staging reads to the selected daily Parquet files. Intermediate and mart models are rebuilt from the accumulated fact data.

This strategy supports replacement of records within the selected dates rather than only appending new GBIF IDs. Automatic selection of refresh windows and cross-date corrections remain future work.

### Validated dataset — June 2025

| Metric | Result |
|---|---:|
| Selected species | 12 |
| Raw GBIF observations | 41,986 |
| Valid observations / observation fact rows | 41,836 |
| Rejected observations | 150 |
| Weather target grid cells | 2,483 |
| Daily weather records | 74,490 |
| Species-grid-day rows | 31,246 |
| Grid-day activity rows | 12,013 |
| Find a Bird mart rows | 10,159 |

### Incremental experiment

A separate copy of the complete DuckDB database was used to simulate a missing day. June 30 was removed from GBIF staging and the observation fact, leaving 40,940 staging rows. The incremental load restored 1,046 staging records and was followed by two reruns using unchanged source data.

| Run | Staging rows | Fact rows | Unique GBIF IDs | Duplicate IDs |
|---|---:|---:|---:|---:|
| Incremental load | 41,986 | 41,836 | 41,836 | 0 |
| Rerun 1 | 41,986 | 41,836 | 41,836 | 0 |
| Rerun 2 | 41,986 | 41,836 | 41,836 | 0 |

All seven compared staging, fact, intermediate and mart models matched the reference database exactly after the reruns, with zero missing or additional rows using bidirectional `EXCEPT ALL`. All 151 dbt data tests passed. These results demonstrate completeness, uniqueness and idempotent reprocessing for the tested window, not yet for every possible source update.

See [the incremental validation notebook](notebooks/test_dbt_incremental.ipynb) and [the Find a Bird notebook](notebooks/test_mart_find_bird.ipynb).

## Project structure

```text
best_bird_pipeline/
├── .github/workflows/
├── config/
│   ├── run_config.json
│   ├── species.json
│   ├── monitoring_config.json
│   └── weather_config.json
├── dbt/
│   ├── dbt_project.yml
│   ├── profiles.yml
│   ├── macros/
│   ├── models/
│   │   ├── staging/
│   │   ├── core/
│   │   ├── intermediate/
│   │   └── marts/
│   └── tests/
├── notebooks/
├── src/best_bird_pipeline/
│   ├── cli.py
│   ├── monitoring_cli.py
│   ├── weather_cli.py
│   ├── config.py
│   ├── extract/          # API clients and schemas
│   ├── pipelines/        # GBIF, monitoring and weather
│   ├── storage/          # S3 and DuckDB access
│   └── utils/            # Dates, HTTP retries and logging
├── terraform/
├── tests/
│   └── integration/
├── .env.example
├── pyproject.toml
└── uv.lock
```

Selected files and directories are shown; generated files and local data are omitted.

## Getting started

### Prerequisites

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- An AWS account with access to a provisioned S3 bucket
- AWS credentials available through the standard AWS credential provider chain
- A GBIF account for authenticated batch downloads
- Internet access for source APIs and DuckDB extensions
- Local EEA grid and GBIF species reference Parquet files for dbt

### Installation

```bash
git clone https://github.com/Lieser0711/best_bird_pipeline.git
cd best_bird_pipeline
uv sync
cp .env.example .env
mkdir -p data
```

Configure the local environment file with the appropriate values. Use absolute paths for dbt's local file settings to avoid working-directory ambiguity.

```dotenv
AWS_REGION=eu-central-1
S3_BUCKET_NAME=your-bucket-name
S3_RAW_PREFIX=raw
S3_MONITORING_PREFIX=monitoring
GBIF_USERNAME=your-gbif-username
GBIF_PASSWORD=your-gbif-password
GBIF_EMAIL=your-email-address
DUCKDB_PATH=/absolute/path/to/data/birdwatching.duckdb
EEA_GRID_PATH=/absolute/path/to/data/reference/eea/eea_grid_10km_de.parquet
SPECIES_REFERENCE_PATH=/absolute/path/to/data/reference/gbif/species_reference.parquet
OPEN_METEO_MODEL=era5
OPEN_METEO_TIMEZONE=Europe/Berlin
OPEN_METEO_BATCH_SIZE=20
OPEN_METEO_REQUEST_INTERVAL_SECONDS=60
```

The weather request interval above is an example for larger runs, not a guarantee of compliance with API quotas. Review the applicable service limits before ingestion. Do not commit `.env` or AWS credentials. The bucket must exist before running ingestion. GitHub Actions uses OIDC with a dedicated pipeline role rather than long-lived AWS access keys.

### Run configuration

`config/run_config.json` defines an inclusive extraction period and overwrite behavior:

```json
{
  "start_date": "2025-06-01",
  "end_date": "2025-06-30",
  "overwrite": false
}
```

`config/species.json` defines the species selection. For example, a minimal configuration is:

```json
{
  "country": "DE",
  "species": [
    {"scientific_name": "Grus grus", "common_name": "Kranich"},
    {"scientific_name": "Parus major", "common_name": "Kohlmeise"}
  ]
}
```

Keep the full project species configuration to reproduce the 12-species MVP. `config/weather_config.json` defines complete-month weather windows and overwrite behavior. `config/monitoring_config.json` defines monitoring granularity, daily lookback, historical start and overwrite behavior. CLI arguments override corresponding JSON values; configuration files remain required.

### Running GBIF ingestion

```bash
# Default configuration
uv run ingest-gbif

# Isolated single-day extraction
uv run ingest-gbif --start-date 2025-06-15 --end-date 2025-06-15 --raw-prefix sandbox/cli_test

# Isolated multi-day extraction
uv run ingest-gbif --start-date 2025-06-01 --end-date 2025-06-07 --raw-prefix sandbox/cli_test

# Explicit refresh of existing sandbox partitions
uv run ingest-gbif --start-date 2025-06-01 --end-date 2025-06-07 --raw-prefix sandbox/cli_test --overwrite
```

### Reproducing the end-to-end MVP

Run commands from the repository root. The current dbt weather source and weather coverage test are scoped to June 2025. Prepare the local reference Parquet files first, using the EEA grid preparation workflow and GBIF species reference notebook in `notebooks/`.

```bash
# 1. Populate the configured raw prefix with the complete month
uv run ingest-gbif --start-date 2025-06-01 --end-date 2025-06-30 --no-overwrite

# 2. Verify dbt connectivity
uv run --env-file .env dbt debug --project-dir dbt --profiles-dir dbt

# 3. Build the observation branch and its dependencies
uv run --env-file .env dbt run --project-dir dbt --profiles-dir dbt \
  --select +mart_find_bird \
  --vars '{"gbif_start_date":"2025-06-01","gbif_end_date":"2025-06-30"}'

# 4. Ingest weather for the processed target grids
uv run ingest-weather --start-date 2025-06-01 --end-date 2025-06-30 --no-overwrite

# 5. Build the weather branch
uv run --env-file .env dbt run --project-dir dbt --profiles-dir dbt \
  --select +fact_weather_daily

# 6. Validate all models
uv run --env-file .env dbt test --project-dir dbt --profiles-dir dbt
```

Source records can change over time, so fresh API extractions may not reproduce the exact historical validation counts. Use the same raw snapshots and reference files for exact comparisons.

### Reprocessing a selected GBIF day

After the corresponding raw partition has been ingested or refreshed, run:

```bash
uv run --env-file .env dbt run --project-dir dbt --profiles-dir dbt \
  --select stg_gbif__observations+ \
  --vars '{"gbif_start_date":"2025-06-30","gbif_end_date":"2025-06-30"}'
```

This replaces the selected date in incremental models and rebuilds downstream aggregations. Do not use `--full-refresh` with a partial date window when the database contains a larger historical period. Use a separate DuckDB copy for destructive validation experiments.

### Availability monitoring

```bash
uv run monitor-gbif --granularity daily --lookback-days 30
uv run monitor-gbif --granularity monthly --history-start 2025-01-01
```

Daily monitoring is also scheduled through GitHub Actions. Use `--help` with `ingest-gbif`, `ingest-weather` or `monitor-gbif` to see available options.

## Testing and code quality

The validated MVP passed **151 dbt data tests**. Python unit and integration tests cover configuration, date utilities, API clients, retry behavior, schema validation, storage, monitoring, weather ingestion, pipeline logic and CLI behavior. Simulated S3 infrastructure and mocked API responses support repeatable tests without live service access.

The Python coverage requirement is 80%. Run the current suite to obtain up-to-date Python test counts and coverage; the previous ingestion-only figures are no longer representative of the expanded project.

```bash
uv run pytest
uv run pytest -m integration
uv run pytest --cov --cov-report=term-missing
uv run ruff check .
uv run ruff format --check .
```

The CI workflow runs Python tests, coverage and code-quality checks. dbt validation currently runs against a populated local DuckDB database and its configured sources.

## Known limitations

- GBIF records can be published or corrected long after observation. Monitoring is implemented, but automatic refresh decisions and historical backfills are not yet automated.
- The current ingestion targets Germany and a configured subset of species. Historical coverage for 2015–2025 is not yet complete.
- Search and Batch API equivalence was investigated on sample data; it is not guaranteed for every extraction or concurrent source update.
- Completion metadata supports recovery but does not provide atomic multi-object transactions or concurrency protection.
- Incremental dbt validation covers a single date with unchanged source data. Cross-date corrections, global deduplication, empty partitions and failure recovery require additional validation. Separate dbt models do not form one atomic pipeline transaction.
- The current dbt source configuration and weather coverage tests require generalization for larger processing windows.
- Weather coverage is restricted to grid cells with observation activity in the requested month. ERA5 resolution differs from the reference grid, and weather is not yet integrated into the marts.
- Reference datasets and DuckDB are local; rebuilding requires the corresponding reference files and raw snapshots.
- Mocked integration tests do not verify live AWS permissions or API availability. Observation effort and reporting bias remain limitations of analytical interpretation.

## Roadmap

- [x] GBIF Search and Batch API ingestion
- [x] Common schema, validation and partitioned S3 storage
- [x] CLI, unit tests, integration tests and Python CI
- [x] GBIF availability monitoring and scheduled daily snapshots
- [x] Historical weather ingestion for the MVP month
- [x] Spatial assignment to a 10 × 10 km reference grid
- [x] DuckDB integration and dbt transformations
- [x] Find a Bird mart and analytical notebook
- [x] Date-based incremental dbt processing and two-rerun validation
- [ ] Generalize processing windows and strengthen incremental failure handling
- [ ] Schedule monthly availability monitoring and implement refresh decisions
- [ ] Historical backfill for 2015–2025 and automated incremental ingestion
- [ ] Incremental weather updates and analytical weather integration
- [ ] Explore a Region and Discover Hotspots marts
- [ ] Airflow orchestration
- [ ] Streamlit birdwatching explorer

## Data sources and attribution

- [GBIF](https://www.gbif.org/) — bird occurrence records from contributing datasets and taxonomic reference information.
- [Open-Meteo](https://open-meteo.com/) — historical weather data via the Archive API (ERA5).
- [European Environment Agency](https://www.eea.europa.eu/) — European reference grid.
- [GISCO](https://ec.europa.eu/eurostat/web/gisco) — country boundaries used to select German grid cells.

GBIF occurrence records are subject to their respective dataset licenses. Retain source attribution and cite relevant GBIF download DOIs when publishing analyses. Follow the applicable weather and spatial data attribution requirements. Source-data licenses are separate from any license applied to this project's code.
