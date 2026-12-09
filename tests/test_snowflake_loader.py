"""Unit tests for the safe Snowflake RAW table loader."""

from __future__ import annotations

import pytest

from cms_platform.ingest import snowflake_loader as loader


def test_expected_csv_rows_excludes_header_and_handles_quoted_newlines(tmp_path):
    path = tmp_path / "sample.csv"
    path.write_text(
        'ID,NAME\n'
        '1,"Hospital One"\n'
        '2,"Hospital\nTwo"\n',
        encoding="utf-8",
    )

    assert loader._expected_csv_rows(path) == 2


def test_expected_csv_rows_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        loader._expected_csv_rows(tmp_path / "missing.csv")


def test_expected_csv_rows_rejects_empty_file(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="CSV is empty"):
        loader._expected_csv_rows(path)


def test_load_raw_tables_rejects_invalid_date_folder(monkeypatch):
    monkeypatch.setattr(
        loader,
        "get_connection",
        lambda: pytest.fail("Should not connect for an invalid date"),
    )

    with pytest.raises(ValueError, match="Invalid date folder"):
        loader.load_raw_tables("date=2026-99-99")


class StageCursor:
    def __init__(self, files):
        self.files = files

    def execute(self, sql):
        self.sql = sql

    def fetchall(self):
        return self.files


def test_stage_folder_accepts_exact_expected_file():
    cursor = StageCursor([
        ("raw/cms_hospital_info/date=2026-12-09/cms_hospital_info.csv", 123, "md5", "date")
    ])

    loader._validate_stage_folder(
        cursor,
        "cms_hospital_info",
        "date=2026-12-09",
    )


def test_stage_folder_rejects_missing_files():
    cursor = StageCursor([])

    with pytest.raises(RuntimeError, match="expected exactly one staged file"):
        loader._validate_stage_folder(
            cursor,
            "cms_hospital_info",
            "date=2026-12-09",
        )


def test_stage_folder_rejects_multiple_files():
    cursor = StageCursor([
        ("raw/cms_hospital_info/date=2026-12-09/cms_hospital_info.csv", 123, "md5", "date"),
        ("raw/cms_hospital_info/date=2026-12-09/extra.csv", 123, "md5", "date"),
    ])

    with pytest.raises(RuntimeError, match="expected exactly one staged file"):
        loader._validate_stage_folder(
            cursor,
            "cms_hospital_info",
            "date=2026-12-09",
        )


def test_stage_folder_rejects_wrong_filename():
    cursor = StageCursor([
        ("raw/cms_hospital_info/date=2026-12-09/wrong.csv", 123, "md5", "date")
    ])

    with pytest.raises(RuntimeError, match="expected staged file"):
        loader._validate_stage_folder(
            cursor,
            "cms_hospital_info",
            "date=2026-12-09",
        )


class CopyCursor:
    def __init__(self, results):
        self.results = results
        self.statements = []

    def execute(self, sql):
        self.statements.append(sql)

    def fetchall(self):
        return self.results


def test_copy_rejects_zero_results():
    cursor = CopyCursor([])

    with pytest.raises(RuntimeError, match="expected exactly one COPY result"):
        loader._copy_to_temp(
            cursor=cursor,
            table="cms_hospital_info",
            columns=loader.RAW_TABLES["cms_hospital_info"],
            date_folder="date=2026-12-09",
            expected_rows=5_000,
        )


def test_copy_rejects_multiple_results():
    cursor = CopyCursor([
        ("file1.csv", "LOADED", 5_000, 5_000),
        ("file2.csv", "LOADED", 5_000, 5_000),
    ])

    with pytest.raises(RuntimeError, match="expected exactly one COPY result"):
        loader._copy_to_temp(
            cursor=cursor,
            table="cms_hospital_info",
            columns=loader.RAW_TABLES["cms_hospital_info"],
            date_folder="date=2026-12-09",
            expected_rows=5_000,
        )


@pytest.mark.parametrize(
    ("status", "rows_loaded"),
    [
        ("LOAD_SKIPPED", 5_000),
        ("PARTIALLY_LOADED", 4_999),
        ("LOAD_FAILED", 0),
        ("LOADED", 0),
    ],
)
def test_copy_rejects_unsuccessful_or_zero_row_result(status, rows_loaded):
    cursor = CopyCursor([
        ("cms_hospital_info.csv", status, 5_000, rows_loaded)
    ])

    with pytest.raises(RuntimeError, match="expected one LOADED file with rows"):
        loader._copy_to_temp(
            cursor=cursor,
            table="cms_hospital_info",
            columns=loader.RAW_TABLES["cms_hospital_info"],
            date_folder="date=2026-12-09",
            expected_rows=5_000,
        )


class TransactionCursor:
    def __init__(self, fail_on_second_insert=False):
        self.statements = []
        self.insert_count = 0
        self.fail_on_second_insert = fail_on_second_insert

    def execute(self, sql):
        self.statements.append(sql)
        normalized = sql.strip().upper()

        if normalized.startswith("INSERT INTO"):
            self.insert_count += 1
            if self.fail_on_second_insert and self.insert_count == 2:
                raise RuntimeError("Simulated second-table insert failure")

    def fetchone(self):
        return (100,)


def test_replace_tables_commits_after_both_tables():
    cursor = TransactionCursor()

    loader._replace_tables(cursor)

    statements = [sql.strip().upper() for sql in cursor.statements]

    assert statements[0] == "BEGIN TRANSACTION"
    assert sum(sql.startswith("DELETE FROM") for sql in statements) == 2
    assert sum(sql.startswith("INSERT INTO") for sql in statements) == 2
    assert statements[-1] == "COMMIT"
    assert "ROLLBACK" not in statements


def test_replace_tables_rolls_back_if_second_insert_fails():
    cursor = TransactionCursor(fail_on_second_insert=True)

    with pytest.raises(RuntimeError, match="second-table insert failure"):
        loader._replace_tables(cursor)

    statements = [sql.strip().upper() for sql in cursor.statements]

    assert statements[0] == "BEGIN TRANSACTION"
    assert statements[-1] == "ROLLBACK"
    assert "COMMIT" not in statements
