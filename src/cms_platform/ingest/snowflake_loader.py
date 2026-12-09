
"""Safely replace CMS Snowflake RAW tables from a validated S3 batch.

All files are copied into temporary tables and validated before either
permanent RAW table is changed. Both replacements then run in one transaction.
"""

from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from cms_platform.common.settings import BRONZE_DIR
from cms_platform.common.snowflake import get_connection

RAW_TABLES: dict[str, list[str]] = {
    "cms_hospital_info": [
        "FACILITY_ID", "FACILITY_NAME", "ADDRESS", "CITY", "STATE", "ZIP_CODE",
        "COUNTY", "TELEPHONE_NUMBER", "HOSPITAL_TYPE", "HOSPITAL_OWNERSHIP",
        "EMERGENCY_SERVICES", "HOSPITAL_OVERALL_RATING",
        "HOSPITAL_OVERALL_RATING_FOOTNOTE",
    ],
    "cms_ed_measures": [
        "FACILITY_ID", "MEASURE_ID", "MEASURE_NAME", "START_DATE", "END_DATE",
        "SCORE_NUMERIC", "SCORE_RAW", "SCORE_AVAILABLE", "SAMPLE_SIZE", "FOOTNOTE",
    ],
}

REQUIRED_FIELDS = {
    "cms_hospital_info": [
        "FACILITY_ID", "FACILITY_NAME", "STATE", "HOSPITAL_TYPE",
    ],
    "cms_ed_measures": [
        "FACILITY_ID", "MEASURE_ID", "START_DATE", "END_DATE", "SCORE_AVAILABLE",
    ],
}

MINIMUM_ROWS = {
    "cms_hospital_info": 4_000,
    "cms_ed_measures": 20_000,
}

DATABASE = "CMS_DB"
SCHEMA = "RAW"
STAGE = f"@{DATABASE}.{SCHEMA}.CMS_STAGE"
FILE_FORMAT = f"{DATABASE}.{SCHEMA}.CMS_CSV"


def _expected_csv_rows(path: Path) -> int:
    """Count CSV data records, excluding the header."""
    if not path.is_file():
        raise FileNotFoundError(f"Validated bronze CSV not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            next(reader)
        except StopIteration:
            raise ValueError(f"CSV is empty (missing header): {path}") from None
        return sum(1 for _ in reader)


def _fetch_count(cursor: Any, table: str) -> int:
    cursor.execute(f"SELECT COUNT(*) FROM {table}")
    return int(cursor.fetchone()[0])


def _validate_stage_folder(cursor: Any, table: str, date_folder: str) -> None:
    stage_path = f"{STAGE}/{table}/{date_folder}/"
    cursor.execute(f"LIST {stage_path}")
    files = cursor.fetchall()

    expected_filename = f"{table}.csv"

    if len(files) != 1:
        raise RuntimeError(
            f"{table}: expected exactly one staged file, "
            f"found {len(files)} at {stage_path}"
        )

    staged_filename = str(files[0][0]).rsplit("/", 1)[-1]
    if staged_filename != expected_filename:
        raise RuntimeError(
            f"{table}: expected staged file {expected_filename!r}, "
            f"found {staged_filename!r}"
        )

    print(f"{table}: LIST verified {expected_filename} at {stage_path}")


def _copy_to_temp(
    cursor: Any,
    table: str,
    columns: list[str],
    date_folder: str,
    expected_rows: int,
) -> int:
    temp_table = f"{DATABASE}.{SCHEMA}.{table.upper()}_LOAD_TMP"
    permanent_table = f"{DATABASE}.{SCHEMA}.{table.upper()}"

    cursor.execute(
        f"CREATE OR REPLACE TEMPORARY TABLE {temp_table} LIKE {permanent_table}"
    )

    stage_path = f"{STAGE}/{table}/{date_folder}/"
    positions = ", ".join(f"${i}" for i in range(1, len(columns) + 1))
    target_columns = ", ".join(columns + ["SOURCE_FILE", "LOADED_AT"])

    cursor.execute(
        f"""
        COPY INTO {temp_table} ({target_columns})
        FROM (
            SELECT {positions}, METADATA$FILENAME, CURRENT_TIMESTAMP()
            FROM {stage_path}
        )
        FILE_FORMAT = (FORMAT_NAME = '{FILE_FORMAT}')
        ON_ERROR = 'ABORT_STATEMENT'
        """
    )

    copy_results = cursor.fetchall()

    print(f"{table}: COPY INTO returned {len(copy_results)} file result(s)")

    if len(copy_results) != 1:
        raise RuntimeError(
            f"{table}: expected exactly one COPY result, "
            f"found {len(copy_results)}. Results: {copy_results}"
        )

    copy_result = copy_results[0]
    copy_status = str(copy_result[1]).upper()
    copy_rows = int(copy_result[3])

    if copy_status != "LOADED" or copy_rows <= 0:
        raise RuntimeError(
            f"{table}: expected one LOADED file with rows; "
            f"status={copy_status}, rows_loaded={copy_rows}. "
            f"Results: {copy_results}"
        )

    staged_rows = _fetch_count(cursor, temp_table)

    if staged_rows != expected_rows or copy_rows != expected_rows:
        raise RuntimeError(
            f"{table}: row-count mismatch; CSV={expected_rows}, "
            f"COPY={copy_rows}, temporary table={staged_rows}"
        )

    if staged_rows < MINIMUM_ROWS[table]:
        raise RuntimeError(
            f"{table}: {staged_rows} rows is below the required "
            f"minimum of {MINIMUM_ROWS[table]}"
        )

    null_conditions = " OR ".join(
        f"{field} IS NULL" for field in REQUIRED_FIELDS[table]
    )
    cursor.execute(
        f"SELECT COUNT(*) FROM {temp_table} WHERE {null_conditions}"
    )
    invalid_rows = int(cursor.fetchone()[0])

    if invalid_rows:
        raise RuntimeError(
            f"{table}: {invalid_rows} row(s) contain NULL required fields"
        )

    print(
        f"{table}: validated {staged_rows:,} rows "
        f"from 1 loaded file"
    )
    return staged_rows


def _replace_tables(cursor: Any) -> None:
    cursor.execute("BEGIN TRANSACTION")
    try:
        for table, columns in RAW_TABLES.items():
            permanent_table = f"{DATABASE}.{SCHEMA}.{table.upper()}"
            temp_table = f"{DATABASE}.{SCHEMA}.{table.upper()}_LOAD_TMP"
            target_columns = ", ".join(columns + ["SOURCE_FILE", "LOADED_AT"])

            cursor.execute(f"DELETE FROM {permanent_table}")
            cursor.execute(
                f"""
                INSERT INTO {permanent_table} ({target_columns})
                SELECT {target_columns}
                FROM {temp_table}
                """
            )
            print(
                f"{table}: replaced {_fetch_count(cursor, permanent_table):,} rows"
            )

        cursor.execute("COMMIT")
    except Exception:
        cursor.execute("ROLLBACK")
        raise


def load_raw_tables(date_folder: str) -> dict[str, int]:
    """Validate a batch completely, then atomically replace both RAW tables."""
    if not re.fullmatch(r"date=\d{4}-\d{2}-\d{2}", date_folder):
        raise ValueError(f"Invalid date folder: {date_folder!r}")

    try:
        datetime.strptime(date_folder[5:], "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"Invalid date folder: {date_folder!r}") from None

    expected_rows = {
        table: _expected_csv_rows(BRONZE_DIR / f"{table}.csv")
        for table in RAW_TABLES
    }

    connection = get_connection()
    cursor = None

    try:
        cursor = connection.cursor()

        # Stage checks, temporary-table DDL, COPY, and validation happen
        # before the permanent-table replacement transaction.
        for table, columns in RAW_TABLES.items():
            _validate_stage_folder(cursor, table, date_folder)
            _copy_to_temp(
                cursor, table, columns, date_folder, expected_rows[table]
            )

        _replace_tables(cursor)
        return expected_rows

    finally:
        try:
            if cursor is not None:
                cursor.close()
        finally:
            connection.close()
