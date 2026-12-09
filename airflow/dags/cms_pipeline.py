"""
CMS hospital pipeline: scheduled pull from data.cms.gov, validated before landing.

Once a month this DAG:

  1. check_for_updates   - reads the CMS catalog metadata and compares each
                           dataset's `modified` date with RAW.CMS_LOAD_STATE.
                           If nothing changed, every later task is SKIPPED
                           (not failed). Trigger with force_reload = true to
                           reload anyway.
  2. download_cms_files  - downloads both CSVs from the catalog's downloadURL
  3. standardize_ed      - keeps the Emergency Department rows (pandas)
  4. validate_and_land   - the config-driven loader; fails the run on any
                           validation error, so nothing invalid reaches S3
  5. upload_to_s3        - s3://<bucket>/raw/<table>/date=<YYYY-MM-DD>/<table>.csv
  6. load_raw            - validates staged files, then transactionally replaces both RAW tables
  7. dbt_build           - dbt deps, dbt source freshness, dbt build (models + tests)
  8. record_load_state   - one RAW.CMS_LOAD_STATE row per dataset. Runs last,
                           so a run that fails part-way is retried in full.
"""

import os
from datetime import UTC, datetime, timedelta

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator, ShortCircuitOperator
from airflow.providers.amazon.aws.hooks.s3 import S3Hook

DBT_BIN = os.getenv("DBT_BIN", "dbt")
PROJECT_DIR = os.getenv("CMS_PROJECT_DIR", "/opt/airflow/project")  # where docker-compose mounts the repo
DBT_DIR = f"{PROJECT_DIR}/dbt"
BRONZE_DIR = f"{PROJECT_DIR}/data/bronze"

# RAW table -> its columns, in the order the loader writes them
# (same order as snowflake/03_stage_and_raw_tables.sql).
RAW_TABLES = {
    "cms_hospital_info": [
        "FACILITY_ID", "FACILITY_NAME", "ADDRESS", "CITY", "STATE", "ZIP_CODE", "COUNTY",
        "TELEPHONE_NUMBER", "HOSPITAL_TYPE", "HOSPITAL_OWNERSHIP", "EMERGENCY_SERVICES",
        "HOSPITAL_OVERALL_RATING", "HOSPITAL_OVERALL_RATING_FOOTNOTE",
    ],
    "cms_ed_measures": [
        "FACILITY_ID", "MEASURE_ID", "MEASURE_NAME", "START_DATE", "END_DATE", "SCORE_NUMERIC",
        "SCORE_RAW", "SCORE_AVAILABLE", "SAMPLE_SIZE", "FOOTNOTE",
    ],
}

def _check_for_updates(**context) -> bool:
    from cms_platform.ingest.check_updates import check_for_updates

    reload_needed, metadata = check_for_updates()
    # Later tasks use the same catalog metadata (download links, modified dates).
    context["ti"].xcom_push(key="metadata", value=metadata)
    if context["params"]["force_reload"]:
        print("force_reload = true: running the full pipeline anyway.")
        return True
    return reload_needed


def _download(**context) -> None:
    from cms_platform.ingest.download import download_all

    download_all(context["ti"].xcom_pull(task_ids="check_for_updates", key="metadata"))


def _standardize_ed() -> None:
    from cms_platform.ingest.standardize_ed import run

    run()


def _validate_and_land() -> None:
    from cms_platform.ingest.loader import load_all_sources

    # Raises ValidationFailedError (and fails the task) if any check fails.
    load_all_sources(halt_on_failure=True)


def _upload_to_s3() -> str:
    bucket = os.environ["S3_BUCKET"]
    date_folder = f"date={datetime.now(UTC):%Y-%m-%d}"
    hook = S3Hook(aws_conn_id="aws_default")
    for table in RAW_TABLES:
        key = f"raw/{table}/{date_folder}/{table}.csv"
        hook.load_file(filename=f"{BRONZE_DIR}/{table}.csv", key=key, bucket_name=bucket, replace=True)
        print(f"Uploaded s3://{bucket}/{key}")
    return date_folder

def _load_raw(**context) -> None:
    from cms_platform.ingest.snowflake_loader import load_raw_tables

    date_folder = context["ti"].xcom_pull(task_ids="upload_to_s3")
    if not date_folder:
        raise RuntimeError("upload_to_s3 did not return a date folder")

    loaded_rows = load_raw_tables(date_folder)

    for table, row_count in loaded_rows.items():
        print(f"{table}: loaded {row_count:,} rows into Snowflake RAW")

def _record_load_state(**context) -> None:
    from cms_platform.ingest.check_updates import record_load_state

    metadata = context["ti"].xcom_pull(task_ids="check_for_updates", key="metadata")
    record_load_state(metadata, context["run_id"])


default_args = {
    "owner": "hari",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="cms_hospital_pipeline",
    description="CMS catalog -> download -> validate -> S3 -> Snowflake (validated transactional RAW load) -> dbt build",
    default_args=default_args,
    start_date=datetime(2026, 1, 1),
    schedule="@monthly",
    catchup=False,
    is_paused_upon_creation=True,
    max_active_runs=1,
    params={"force_reload": Param(False, type="boolean", description="Reload even if CMS has not changed the data.")},
    tags=["cms", "snowflake", "dbt", "s3"],
) as dag:

    check_for_updates = ShortCircuitOperator(
        task_id="check_for_updates",
        python_callable=_check_for_updates,
    )

    download_cms_files = PythonOperator(task_id="download_cms_files", python_callable=_download)

    standardize_ed = PythonOperator(task_id="standardize_ed", python_callable=_standardize_ed)

    validate_and_land = PythonOperator(task_id="validate_and_land", python_callable=_validate_and_land)

    upload_to_s3 = PythonOperator(task_id="upload_to_s3", python_callable=_upload_to_s3)

    load_raw = PythonOperator(
        task_id="load_raw",
        python_callable=_load_raw,
    )

    dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command=(
            f"cd {DBT_DIR} && {DBT_BIN} deps && {DBT_BIN} source freshness && {DBT_BIN} build"
        ),
    )

    record_load_state = PythonOperator(task_id="record_load_state", python_callable=_record_load_state)

    (
        check_for_updates
        >> download_cms_files
        >> standardize_ed
        >> validate_and_land
        >> upload_to_s3
        >> load_raw
        >> dbt_build
        >> record_load_state
    )
