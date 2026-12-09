# CMS Hospital Performance Platform

![Snowflake](https://img.shields.io/badge/Snowflake-29B5E8?style=flat&logo=snowflake&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-FF694B?style=flat&logo=dbt&logoColor=white)
![Apache
Airflow](https://img.shields.io/badge/Apache%20Airflow-017CEE?style=flat&logo=apacheairflow&logoColor=white)
![AWS
S3](https://img.shields.io/badge/AWS%20S3-569A31?style=flat&logo=amazons3&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat&logo=docker&logoColor=white)
![Power
BI](https://img.shields.io/badge/Power%20BI-F2C811?style=flat&logo=powerbi&logoColor=black)

------------------------------------------------------------------------

## Project Overview

> **Where are emergency room waits longest, and which kinds of hospitals
> have them? And how much faster could each hospital be if it matched
> similar hospitals?**

This project is built for **hospital leaders** who want to compare their
emergency room (ER) with similar hospitals: are we slower than other
high-volume acute care hospitals, by how many minutes, and for which
patient group?

It combines two public datasets from CMS (the Centers for Medicare &
Medicaid Services), joined by hospital ID: **Hospital General
Information** (one row per hospital: type, ownership, state, emergency
services) and the **Emergency Department measures** of **Timely and
Effective Care**. Airflow pulls both files from data.cms.gov on a
schedule, only when CMS publishes new data, validates them before they
reach Amazon S3, loads them into Snowflake, and dbt builds a tested star
schema and three answer tables for Power BI.

**What the ER time measures mean.** The OP_18 measures are the **median
time patients spend in the emergency department, from arrival to
departure**. That is the whole ER visit, not the wait before being seen.
This README calls it "time in the ER".

## Key Findings

From the validated run on the CMS release of October 2026. ER times
(OP_18a-d) cover **January-December 2025**. The main measure is
**OP_18b**: time in the ER for discharged patients.

-   **Longest and shortest by state:** Among the 48 states with at least
    10 hospitals compared, the median time in the ER is longest in
    **Maryland (236 min)**, Rhode Island (217.5), Massachusetts (212)
    and New York (207). It is shortest in **North Dakota (104 min)**,
    South Dakota (114), Nebraska (117) and Kansas (119). In Maryland,
    87% of hospitals are slower than their peer-group median.
-   **Busier ERs are slower:** The median for acute care hospitals is
    **170 min**, against **114 min** for critical access hospitals.
    Within acute care, time in the ER rises with ER volume: **134 min**
    (low), 168 (medium), 191 (high) and **193** (very high).
-   **How much faster hospitals could be:** 1,774 of 3,608 hospitals
    (49%) are slower than similar hospitals. If each matched its peer
    median, the median hospital among them would be **25 minutes
    faster** per discharged patient. One in ten would be at least **71
    minutes** faster, and the largest gap is **201 minutes**.
-   **Patient groups:** Across hospitals, the median time in the ER is
    **294 min for transferred patients** (OP_18d), **245 min for mental
    health patients** (OP_18c), 157 min for all patients (OP_18a) and
    152 min for discharged patients (OP_18b). At the 2,723 hospitals
    that report both, mental health patients spend a median **80
    minutes longer** than discharged patients, and longer at 92% of
    those hospitals.

`snowflake/04_validation_queries.sql` (section 8) reproduces these
numbers.

## Architecture

![Architecture](docs/architecture.png)

**Pipeline flow**

1.  **Data Sources** -- Two public CMS datasets on data.cms.gov:
    Hospital General Information and Timely and Effective Care --
    Hospital.
2.  **Ingestion & Validation** -- Python reads each dataset's catalog
    metadata, downloads the files only when CMS published new data,
    keeps the Emergency Department rows (pandas), and validates both
    files against YAML configs. Nothing invalid moves on.
3.  **Data Storage** -- The validated files land in Amazon S3 under one
    dated folder per run.
4.  **Data Warehouse** -- Snowflake loads the files into RAW tables with
    `COPY INTO`, through a storage integration and an external stage.
5.  **Data Processing** -- dbt builds staging, intermediate and mart
    layers in Snowflake, with tests, ending in a star schema and three
    answer tables.
6.  **Analytics** -- Power BI reads the marts: ER time by state, by
    hospital type, and each hospital against similar hospitals.

**Orchestration** -- One Airflow DAG, running in Docker, runs every step
in order once a month and skips the run when nothing changed.

See [`docs/architecture_detailed.png`](docs/architecture_detailed.png)
for a more detailed diagram.

## Tech Stack

| Technology | Purpose |
|---|---|
| Python (pandas, requests) | Reads the CMS catalog, downloads and standardizes the files, validates them |
| Amazon S3 and IAM | Stores the validated files; least-privilege writer user and read role |
| Snowflake | Loads the files with `COPY INTO` and stores every layer |
| dbt (with `dbt_utils`) | SQL transformations, star schema, peer benchmarking and data tests |
| Apache Airflow | Schedules and orchestrates the whole pipeline |
| Docker Compose | Runs Airflow locally |
| SQL | Snowflake setup, loading, models and validation queries |
| Power BI | Dashboard on the mart tables |
| GitHub Actions | CI: `ruff`, `pytest`, `dbt parse` |

## Key Features

-   **Reloads only when CMS publishes new data:** The first task reads
    the CMS catalog metadata, compares each dataset's last-updated date
    with the last one loaded, and skips the run if nothing changed.
    Download links also come from the catalog, never hard-coded.
-   **Config-driven validation:** One loader checks both sources against
    YAML configs (columns, types, required fields, keys) before anything
    is uploaded.
-   **S3 landing and Snowflake loading:** Files land in dated S3 folders
    and load into Snowflake with `COPY INTO`. Every raw row keeps its
    source file and load time.
-   **Layered data models:** dbt builds staging, intermediate, and mart
    layers, ending in a star schema and three answer tables.
-   **Peer benchmarking:** Each hospital is compared with the median of
    similar hospitals (same hospital type and ER volume), showing how
    many minutes faster it could be.
-   **Hospital ID protection:** Hospital IDs are kept as 6-character
    text at every layer, so IDs with leading zeros still match across
    datasets.
-   **Orchestration with Airflow:** One DAG checks for updates,
    downloads, validates, uploads, loads, and builds the dbt models,
    with retries.
-   **Credential separation:** Uses environment variables, Snowflake
    key-pair authentication, and an AWS storage integration rather than
    embedding credentials in SQL files.
-   **Data quality:** Includes 73 dbt tests and source freshness checks.
    All 73 passed during the validated project run.

## Why Airflow

CMS republishes these files a few times a year, and the pipeline crosses
four systems: the CMS website, S3, Snowflake and dbt. Airflow schedules
the run, retries a failed step such as a download timeout, skips the run
when CMS has not changed the data, and keeps a history of every run. The
load-state table is written only by the last task, so a run that fails
part-way is simply retried in full next time.

## Data Model

dbt builds four layers in `CMS_DB`:

-   **STAGING** (views): `stg_hospital__attributes`,
    `stg_ed__throughput` -- types cast, IDs padded, "Not Available"
    turned into NULL.
-   **INTERMEDIATE** (views): `int_hospital_ed_summary` (one row per
    hospital, the ER measures side by side) and
    `int_hospital_peer_group` (each comparable hospital's peer group).
-   **MARTS** (tables), a star schema:
    -   `dim_hospital` -- one row per hospital: details, ER volume
        group, peer group and coverage flags.
    -   `dim_measure` -- the 7 ER measures: name, patient group, unit,
        lower-is-better.
    -   `dim_reporting_period` -- each measure's start and end date.
    -   `fact_ed_measure` -- hospital x measure: value and availability.
-   **MARTS**, the three answer tables:
    -   `mart_er_time_vs_peers` -- each hospital's value, peer median,
        gap, and minutes faster if it matched similar hospitals.
    -   `mart_er_time_by_state` -- median and percentiles per state, and
        the share of hospitals slower than their peers.
    -   `mart_er_time_by_hospital_type` -- median and percentiles by
        hospital type, ER volume group and ownership.

## How "Similar Hospitals" Is Defined

A hospital is compared only if it has emergency services and CMS reports
its ER volume group (EDV: low, medium, high or very high). Its **peer
group** is its hospital type plus its ER volume group, for example
"Acute Care Hospitals · high". If that group has fewer than 10
hospitals (the dbt variable `peer_group_min_size`), the hospital is
compared with all hospitals of its type instead. For each measure,
**gap = hospital value − peer-group median**, using only hospitals
with a reported value. **Minutes faster if it matched similar
hospitals** is the gap when it is positive, and 0 otherwise.

## Data Issues Found and Fixed

The two CMS datasets are real public data. Profiling them showed these
problems, and the pipeline handles each one:

-   **Hospital IDs with leading zeros** (for example `010001`) become
    `10001` if read as numbers and stop matching the other dataset.
    **856 of the 5,435 hospitals** have one. IDs are read as text at
    every layer, padded to 6 characters, and tested. 164 IDs also
    contain a letter (for example `01014F`), so the ID can't be a number
    anyway.
-   **128,728 rows for other conditions** (sepsis, colonoscopy,
    cataract surgery and more) are in the Timely and Effective Care
    file. Only the **32,585 Emergency Department rows** are kept.
-   **9,911 values reported as "Not Available"** are stored as empty
    values with an availability flag instead of breaking numeric columns.
-   **ER volume is a category** (low to very high), not a number. It is
    kept as a volume group and used to find similar hospitals.
-   **1,775 hospitals have no emergency department or no ER data.** 934
    have no emergency services, 202 have emergency services but no ED
    rows, and 639 have ED rows but no ER volume group. They are flagged
    in `dim_hospital` and left out of comparisons, not dropped.
-   **3 peer groups are smaller than 10 hospitals** (Department of
    Defense hospitals with low, high and very high ER volume). Those 16
    hospitals are compared within their hospital type instead.
-   **ER measures use different reporting periods:** EDV and OP_22
    cover January-December 2024, and OP_18a-d and OP_23 cover
    January-December 2025. Each measure keeps its own dates in
    `dim_reporting_period`.

Counts come from the validated run. The dbt tests confirm these rules
on every run.

## Repository Structure

``` text
CMS-Hospital-Performance-Platform/
├── docker-compose.yaml          # Airflow in Docker
├── .env.example                 # Safe environment-variable template
├── pyproject.toml               # Python package and dev tools
├── SETUP_GUIDE.md               # AWS, Snowflake, Airflow, and Power BI setup
├── RUNBOOK.md                   # Detect and fix problems
├── run_commands.txt             # Useful commands
├── .github/workflows/ci.yml     # ruff + pytest + dbt parse
├── airflow/
│   ├── Dockerfile               # Airflow image, providers, dbt in its own venv
│   └── dags/cms_pipeline.py     # The cms_hospital_pipeline DAG
├── snowflake/
│   ├── 01_setup_account.sql     # Warehouse, database, role, service user, monitor
│   ├── 02_storage_integration.sql   # S3 storage integration
│   ├── 03_stage_and_raw_tables.sql  # File format, stage, RAW and load-state tables
│   └── 04_validation_queries.sql    # Read-only checks to run by hand
├── aws/                         # IAM read, trust, and writer policies
├── src/cms_platform/
│   ├── ingest/
│   │   ├── check_updates.py     # Catalog dates vs RAW.CMS_LOAD_STATE
│   │   ├── download.py          # Catalog metadata + file download
│   │   ├── standardize_ed.py    # Emergency Department rows (pandas)
│   │   ├── loader.py            # Config-driven validation -> data/bronze/
│   │   └── validate.py          # Validation rules
│   ├── config/sources/          # cms_hospital_info.yml, cms_ed.yml
│   └── common/                  # settings, Snowflake connection, logging, errors
├── dbt/
│   ├── models/
│   │   ├── staging/             # Typed, cleaned sources
│   │   ├── intermediate/        # ER summary, peer groups
│   │   └── marts/               # Star schema + 3 answer tables
│   ├── seeds/measure_reference.csv
│   └── macros/                  # Schema naming
├── tests/                       # pytest: loader, standardize, update check
├── scripts/
│   └── generate_snowflake_keypair.py
├── keys/                        # Private key lives here (git-ignored)
├── docs/                        # Architecture diagrams and dashboard screenshots
└── powerbi/                     # Power BI report
```

## Getting Started

The complete setup instructions are in
[`SETUP_GUIDE.md`](SETUP_GUIDE.md). The main steps are:

1.  **Install the Python packages:**

    ``` bash
    pip install -e ".[dev]"
    ```

2.  **Configure Snowflake:** Generate the key pair with
    `scripts/generate_snowflake_keypair.py`, then run
    `snowflake/01_setup_account.sql`.

3.  **Prepare AWS and connect it to Snowflake:** Create the bucket, the
    writer user and the read role from the files in `aws/`, then run
    `snowflake/02_storage_integration.sql` and
    `snowflake/03_stage_and_raw_tables.sql`.

4.  **Configure environment variables:** Copy `.env.example` to `.env`
    and enter your own AWS, Snowflake and Airflow settings. Keep `.env`
    private and do not commit it.

5.  **Start Airflow:**

    ``` bash
    docker compose up -d --build
    ```

6.  **Run the pipeline:** Open <http://localhost:8080>, unpause the
    `cms_hospital_pipeline` DAG and trigger it.

The DAG is scheduled monthly. It can stay paused when you are not
running the pipeline.

## Pipeline Implementation

### 1. Check for updates (`check_for_updates`)

`check_updates.py` reads each dataset's record from the CMS catalog
(`https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/<id>`)
and compares its `modified` date with the latest one in
`RAW.CMS_LOAD_STATE`. If either dataset is newer, or nothing was loaded
yet, the run continues and both datasets are reloaded, so they always
come from the same CMS refresh. Otherwise every later task is skipped,
not failed. The DAG parameter `force_reload` runs the pipeline anyway.

### 2. Download (`download_cms_files`)

`download.py` streams both CSV files from the catalog's `downloadURL` to
`data/raw/`. The links come from the catalog on every run, because CMS
changes them with each release.

### 3. Standardize the ER rows (`standardize_ed`)

`standardize_ed.py` reads the Timely and Effective Care file as text,
keeps the "Emergency Department" rows, pads hospital IDs to 6
characters, turns minute and percentage scores into numbers ("Not
Available" becomes empty with `score_available = False`), keeps the EDV
volume group as text, and converts dates to `YYYY-MM-DD`.

### 4. Validate (`validate_and_land`)

`loader.py` checks both files against their YAML configs in
`config/sources/`: expected columns, types, required fields, unique keys,
value ranges and a minimum row count. Hospital IDs are read as text at
read time. If any check fails, the task fails and nothing is written to
`data/bronze/`, so invalid data never reaches S3.

### 5. Upload to S3 (`upload_to_s3`)

The two validated files are uploaded to
`s3://<BUCKET_NAME>/raw/<table>/date=<YYYY-MM-DD>/<table>.csv` by an IAM
user that can only write under `raw/`.

### 6. Load into Snowflake (`load_raw`)

For each table, `TRUNCATE` and then `COPY INTO` from that run's date
folder, adding `SOURCE_FILE` and `LOADED_AT` to every row, with
`ON_ERROR = 'ABORT_STATEMENT'`. Truncating also clears Snowflake's load
history for the table, so re-running the DAG reloads cleanly.

### 7. Build the models (`dbt_build`)

`dbt deps`, `dbt source freshness` (warns if RAW is older than 120
days), then `dbt build`, which builds every model and runs every test.

### 8. Record the load (`record_load_state`)

One row per dataset goes into `RAW.CMS_LOAD_STATE` with the CMS
`modified` date just loaded. This runs last, only after everything
succeeded.

## Validation Results

The project was run end to end on the full CMS files. The validated run
included:

-   **CMS release:** Hospital General Information `modified`
    2026-10-26; Timely and Effective Care -- Hospital `modified`
    2026-10-19.
-   **161,313 rows** read from Timely and Effective Care: **32,585
    Emergency Department rows** kept, 128,728 rows for other conditions
    dropped.
-   **4,655 hospitals** are in both datasets; 780 are in Hospital
    General Information only.
-   **3,660 hospitals compared** with similar hospitals, in 8 peer
    groups: Critical Access Hospitals · low (1,008), Acute Care
    Hospitals · medium (830), · very high (669), · low (566), · high
    (525), Critical Access Hospitals · medium (33), Acute Care --
    Department of Defense · medium (13), and Acute Care -- Department
    of Defense (16 hospitals in the type-only fallback group of 29).
-   **All 73 dbt tests passed**, and source freshness passed for both
    RAW tables.
-   **First DAG run:** all 8 tasks succeeded and recorded one
    `CMS_LOAD_STATE` row per dataset.
-   **Second DAG run:** skipped after `check_for_updates`, because CMS
    had not changed either dataset.
-   **`force_reload` run:** identical row counts in every table.

| Layer | Table | Rows |
|---|---|---|
| RAW | `CMS_HOSPITAL_INFO` | 5,435 |
| RAW | `CMS_ED_MEASURES` | 32,585 |
| MARTS | `DIM_HOSPITAL` | 5,435 |
| MARTS | `DIM_MEASURE` | 7 |
| MARTS | `DIM_REPORTING_PERIOD` | 7 |
| MARTS | `FACT_ED_MEASURE` | 32,585 |
| MARTS | `MART_ER_TIME_VS_PEERS` | 15,653 |
| MARTS | `MART_ER_TIME_BY_STATE` | 259 |
| MARTS | `MART_ER_TIME_BY_HOSPITAL_TYPE` | 151 |

`snowflake/04_validation_queries.sql` reproduces these numbers.

## Limitations

-   **Time in the ER, not time waiting:** OP_18 measures the time from
    arrival to departure, not the wait before being seen by a clinician.
-   **Hospital medians, not visits:** every value is a hospital's median
    over the year, so individual visits and their spread are not
    visible.
-   **One reporting period:** one CMS release is loaded at a time (ER
    times for 2025), so there is no trend over time yet.
-   **Where, not why:** the data shows *where* hospitals are slower, not
    *why*. There is no staffing, bed or boarding data.
-   **Simple peer groups:** similar hospitals are defined by hospital
    type and ER volume only, not by case mix, teaching status or region.
-   **Extreme values are kept as reported:** two hospitals report more
    than 24 hours for mental health patients (OP_18c) and three for
    transferred patients (OP_18d). They count in the medians but can
    dominate the "largest gap" for those measures.
-   **Star rating not used:** the CMS overall star rating is shown in
    `dim_hospital` but not used in any finding, because it already
    includes some ER timeliness measures.

## What I'd Do Next

-   Load earlier CMS releases to track ER times over time.
-   Add bed count or staffing data to explain *why* some hospitals are
    slower than similar hospitals.

## Final Deliverables

-   An Airflow DAG that checks the CMS catalog, downloads only new data,
    validates it, lands it in S3, loads Snowflake, and builds dbt.
-   One-time Snowflake setup scripts and least-privilege AWS policies.
-   A config-driven loader with YAML source configs and pytest tests.
-   dbt staging, intermediate and mart models: a star schema and three
    answer tables, with 73 tests.
-   A Power BI report (`powerbi/`) with screenshots in
    `docs/screenshots/`.
-   Setup documentation and an operations runbook.

## Author

**Hariharan Nadanasabapathi**
