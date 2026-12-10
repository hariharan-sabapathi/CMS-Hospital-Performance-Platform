# CMS Hospital Performance Platform

![Snowflake](https://img.shields.io/badge/Snowflake-29B5E8?style=flat&logo=snowflake&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-FF694B?style=flat&logo=dbt&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache%20Airflow-017CEE?style=flat&logo=apacheairflow&logoColor=white)
![AWS S3](https://img.shields.io/badge/AWS%20S3-569A31?style=flat&logo=amazons3&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat&logo=docker&logoColor=white)
![Power BI](https://img.shields.io/badge/Power%20BI-F2C811?style=flat&logo=powerbi&logoColor=black)

------------------------------------------------------------------------

## Project Overview

> **Where are emergency room waits longest, and which kinds of hospitals
> have them? And how much faster could each hospital be if it matched
> similar hospitals?**

This project is built for **hospital leaders** who want to compare their
emergency room (ER) with similar hospitals: are we slower than other
high-volume acute care hospitals, by how many minutes, and for which
patient group?

It combines two public CMS (Centers for Medicare & Medicaid Services)
datasets, joined by hospital ID: **Hospital General Information** and the
**Emergency Department measures** of **Timely and Effective Care**.
Airflow pulls both from data.cms.gov only when CMS publishes new data,
validates them before they reach Amazon S3, loads them into Snowflake,
and dbt builds a tested star schema and three answer tables for Power BI.

**What the ER time measures mean.** OP_18 is the **median time patients
spend in the emergency department, from arrival to departure**: the whole
visit, not the wait before being seen. This README calls it "time in the
ER".

## Key Findings

From the validated run on the CMS release of October 2026 (ER times cover
**January-December 2025**). The main measure is **OP_18b**: time in the
ER for discharged patients.

-   **Longest and shortest by state:** Among the 48 states with at least
    10 hospitals, the median is longest in **Maryland (236 min)**, Rhode
    Island (217.5), Massachusetts (212) and New York (207), and shortest
    in **North Dakota (104 min)**, South Dakota (114), Nebraska (117) and
    Kansas (119). In Maryland, 87% of hospitals are slower than their
    peer-group median.
-   **Busier ERs are slower:** **170 min** at acute care hospitals vs
    **114 min** at critical access hospitals. Within acute care it rises
    with ER volume: **134 min** (low), 168 (medium), 191 (high), **193**
    (very high).
-   **How much faster hospitals could be:** 1,774 of the 3,608 hospitals
    with an OP_18b value (49%) are slower than similar hospitals. If each
    matched its peer median, the median one would be **25 minutes
    faster** per discharged patient; one in ten would be at least **71
    minutes** faster; the largest gap is **201 minutes**.
-   **Patient groups:** The median is **294 min for transferred
    patients** (OP_18d), **245 min for mental health patients** (OP_18c),
    157 min for all patients and 152 min for discharged patients. At the
    2,723 hospitals that report both, mental health patients stay a
    median **80 minutes longer** than discharged patients.

`snowflake/04_validation_queries.sql` (section 8) reproduces these
numbers.

## Architecture

![Architecture](docs/architecture.png)

**Pipeline flow**

1.  **Data Sources** -- Two public CMS datasets on data.cms.gov.
2.  **Ingestion & Validation** -- Python reads each dataset's catalog
    metadata, downloads the files only when CMS published new data, keeps
    the Emergency Department rows (pandas), and validates both files
    against YAML configs. Nothing invalid moves on.
3.  **Data Storage** -- Validated files land in Amazon S3, one dated
    folder per run.
4.  **Data Warehouse** -- Snowflake loads them into RAW tables with
    `COPY INTO`, through a storage integration and an external stage.
5.  **Data Processing** -- dbt builds staging, intermediate and mart
    layers, with tests, ending in a star schema and three answer tables.
6.  **Analytics** -- Power BI reads the marts.

**Orchestration** -- One Airflow DAG, running in Docker, runs every step
once a month. CMS republishes these files only a few times a year and the
run crosses four systems (CMS, S3, Snowflake, dbt), so Airflow handles
the schedule, retries a failed step such as a download timeout, skips the
run when nothing changed, and keeps a history of every run.

See [`docs/architecture_detailed.png`](docs/architecture_detailed.png)
for the detailed diagram.

## Tech Stack

| Technology | Purpose |
|---|---|
| Python (pandas, requests) | Reads the CMS catalog, downloads, standardizes and validates the files |
| Amazon S3 and IAM | Stores validated files; least-privilege writer user and read role |
| Snowflake | Loads the files with `COPY INTO` and stores every layer |
| dbt (with `dbt_utils`) | Transformations, star schema, peer benchmarking and data tests |
| Apache Airflow | Schedules and orchestrates the pipeline |
| Docker Compose | Runs Airflow locally |
| Power BI | Dashboard on the mart tables |
| GitHub Actions | CI: `ruff`, `pytest`, `dbt parse` |

## Key Features

-   **Reloads only when CMS publishes new data:** The first task compares
    each dataset's `modified` date in the CMS catalog with the last one
    loaded, and skips the run if nothing changed. Download links also
    come from the catalog, never hard-coded.
-   **Config-driven validation:** One loader checks both files against
    YAML configs (columns, types, required fields, keys, row count)
    before anything is uploaded.
-   **Safe reloads:** Every raw row keeps its source file and load time.
    The load-state table is written only by the last task, so a run that
    fails part-way is simply retried in full.
-   **Peer benchmarking:** Each hospital is compared with the median of
    similar hospitals, showing how many minutes faster it could be.
-   **Hospital ID protection:** IDs stay 6-character text at every layer,
    so IDs with leading zeros still match across datasets.
-   **Credential separation:** Environment variables, Snowflake key-pair
    authentication and an AWS storage integration; no credentials in SQL
    files.
-   **Data quality:** 73 dbt tests and source freshness checks, all
    passing in the validated run.

## Data Model

![Data model](docs/data_model.png)

dbt builds four layers in `CMS_DB`: **STAGING** (typed and cleaned
sources), **INTERMEDIATE** (one row per hospital with its ER measures,
and each hospital's peer group), and **MARTS**: a star schema
(`dim_hospital`, `dim_measure`, `dim_reporting_period`,
`fact_ed_measure`) plus three answer tables for Power BI
(`mart_er_time_vs_peers`, `mart_er_time_by_state`,
`mart_er_time_by_hospital_type`).

## How "Similar Hospitals" Is Defined

A hospital is compared only if it has emergency services and CMS reports
its ER volume group (EDV: low, medium, high or very high). Its **peer
group** is its hospital type plus its ER volume group, for example
"Acute Care Hospitals · high". If that group has fewer than 10 hospitals
(dbt variable `peer_group_min_size`), it is compared with all hospitals
of its type instead. For each measure, **gap = hospital value − median of
the *other* hospitals in its peer group**: the hospital is left out of
its own benchmark (leave-one-out), and only hospitals with a reported
value count (`peers_with_value`). **Minutes faster** is the gap when it
is positive, and 0 otherwise.

## Data Issues Found and Fixed

Profiling the real CMS files showed these problems, and the pipeline
handles each one:

-   **Hospital IDs with leading zeros** (for example `010001`) become
    `10001` if read as numbers and stop matching. **856 of the 5,435
    hospitals** have one, and 164 IDs contain a letter (`01014F`). IDs
    are read as text, padded to 6 characters, and tested.
-   **128,728 rows for other conditions** (sepsis, colonoscopy and more)
    are in the Timely and Effective Care file. Only the **32,585
    Emergency Department rows** are kept.
-   **9,911 values reported as "Not Available"** are stored as empty
    values with an availability flag instead of breaking numeric columns.
-   **ER volume is a category** (low to very high), not a number. It is
    kept as a volume group and used to find similar hospitals.
-   **1,775 hospitals have no ER data to compare:** 934 have no emergency
    services, 202 have no ED rows, and 639 have no ER volume group. They
    are flagged in `dim_hospital` and left out of comparisons, not
    dropped.
-   **3 peer groups have fewer than 10 hospitals** (Department of Defense
    hospitals). Those 16 hospitals are compared within their hospital
    type instead.
-   **Measures use different reporting periods:** EDV and OP_22 cover
    2024; OP_18a-d and OP_23 cover 2025. Each measure keeps its own dates
    in `dim_reporting_period`.

## Validation Results

The project was run end to end on the full CMS files (Hospital General
Information `modified` 2026-10-26; Timely and Effective Care 2026-10-19):

-   **161,313 rows** read from Timely and Effective Care; **32,585
    Emergency Department rows** kept.
-   **4,655 hospitals** are in both datasets; 780 are in Hospital General
    Information only.
-   **3,660 hospitals assigned to a peer group** (3,608 of them report
    OP_18b), in 8 peer groups; the smallest has 13 hospitals.
-   **All 73 dbt tests passed**, and source freshness passed for both RAW
    tables.
-   **First DAG run:** all 8 tasks succeeded. **Second run:** skipped
    after `check_for_updates`, because CMS had not changed the data.
    **`force_reload` run:** identical row counts in every table.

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

## Getting Started

Full instructions are in [`SETUP_GUIDE.md`](SETUP_GUIDE.md): set up
Snowflake (`snowflake/01`-`03`), the S3 bucket and IAM policies
(`aws/`), copy `.env.example` to `.env`, then:

``` bash
docker compose up -d --build
```

Open <http://localhost:8080> and trigger the `cms_hospital_pipeline` DAG.
[`RUNBOOK.md`](RUNBOOK.md) explains how to detect and fix problems.

## Repository Structure

``` text
CMS-Hospital-Performance-Platform/
├── airflow/dags/cms_pipeline.py   # The Airflow DAG
├── src/cms_platform/              # Ingestion: update check, download, standardize, validate
├── dbt/models/                    # staging, intermediate, marts
├── snowflake/                     # Setup, stage and RAW tables, validation queries
├── aws/                           # IAM policies
├── tests/                         # pytest
├── docs/                          # Diagrams and dashboard screenshots
├── powerbi/                       # Power BI report
├── docker-compose.yaml
├── SETUP_GUIDE.md
└── RUNBOOK.md
```

## Limitations and Next Steps

-   **Time in the ER, not time waiting:** OP_18 runs from arrival to
    departure, not to being seen by a clinician.
-   **Hospital medians, not visits:** individual visits and their spread
    are not visible.
-   **One reporting period:** no trend over time yet. Next step: load
    earlier CMS releases.
-   **Where, not why:** no staffing, bed or boarding data. Next step: add
    bed count or staffing data to explain the gaps.
-   **Simple peer groups:** defined by hospital type and ER volume only,
    not case mix, teaching status or region.
-   **Extreme values kept as reported:** a few hospitals report more than
    24 hours for OP_18c/OP_18d. They count in the medians but can
    dominate the "largest gap" for those measures.
-   **Star rating not used:** it already includes some ER timeliness
    measures, so it is shown in `dim_hospital` but not used in findings.

## Author

**Hariharan Nadanasabapathi**
