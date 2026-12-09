"""Unit tests for the config-driven loader and validation engine.

The two hospital ID tests check that an ID such as "010001" keeps its
leading zero through the whole load path.
"""

from __future__ import annotations

import pandas as pd
import pytest
import yaml

from cms_platform.common.errors import SourceConfigError, ValidationFailedError
from cms_platform.ingest.loader import (
    _dtype_overrides,
    load_source,
    load_source_config,
    normalize_ccn,
)
from cms_platform.ingest.validate import (
    check_not_null,
    check_range,
    check_row_count_min,
    check_unique,
)

# --- Hospital ID (CCN) protection --------------------------------------------


def test_ccn_leading_zero_survives_naive_pandas_read_when_dtype_forced(tmp_path):
    """An unquoted CCN in a CMS CSV is read as a number (losing the leading
    zero) unless dtype is forced to text at read time."""
    csv_path = tmp_path / "raw.csv"
    csv_path.write_text("Facility ID,Hospital Type\n010001,Acute Care Hospitals\n")

    naive = pd.read_csv(csv_path)
    assert naive["Facility ID"].iloc[0] != "010001"  # read as the number 10001

    fixed = pd.read_csv(csv_path, dtype={"Facility ID": str})
    assert fixed["Facility ID"].iloc[0] == "010001"  # read as text


def test_normalize_ccn_zero_pads_to_six_characters():
    series = pd.Series(["10001", "010001", "1", " 340113 "])
    result = normalize_ccn(series)
    assert list(result) == ["010001", "010001", "000001", "340113"]


def test_normalize_ccn_keeps_missing_values_missing():
    result = normalize_ccn(pd.Series(["10001", None]))
    assert result.iloc[0] == "010001"
    assert pd.isna(result.iloc[1])


def test_dtype_overrides_maps_canonical_name_back_to_raw_header():
    schema = {"facility_id": {"type": "string", "dtype_hint": "str"}}
    column_map = {"Facility ID": "facility_id"}
    overrides = _dtype_overrides(schema, column_map)
    assert overrides == {"Facility ID": str}


def _run_with_project_root(tmp_path, func):
    """Run the loader against a temporary project folder."""
    import cms_platform.ingest.loader as loader_module

    original_root = loader_module.PROJECT_ROOT
    loader_module.PROJECT_ROOT = tmp_path
    try:
        return func()
    finally:
        loader_module.PROJECT_ROOT = original_root


def _hospital_info_config(tmp_path, csv_text: str):
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "hospital_general_information.csv").write_text(csv_text)
    config = {
        "source": "cms_hospital_info_test",
        "file": "data/raw/hospital_general_information.csv",
        "output": "data/bronze/cms_hospital_info.csv",
        "key": ["facility_id"],
        "is_ccn": "facility_id",
        "column_map": {
            "Facility ID": "facility_id",
            "Facility Name": "facility_name",
            "State": "state",
            "Hospital Type": "hospital_type",
            "Hospital overall rating": "hospital_overall_rating",
        },
        "schema": {
            "facility_id": {"type": "string", "required": True, "dtype_hint": "str"},
            "facility_name": {"type": "string", "required": True},
            "state": {"type": "string", "required": True},
            "hospital_type": {"type": "string", "required": True},
            "hospital_overall_rating": {"type": "string", "required": False},
        },
        "validation": [
            {"unique": ["facility_id"]},
            {"not_null": ["facility_id", "state"]},
            {"row_count_min": 1},
        ],
    }
    config_path = tmp_path / "cms_hospital_info_test.yml"
    config_path.write_text(yaml.safe_dump(config, sort_keys=False))
    return config_path


def test_full_ingest_path_preserves_ccn(tmp_path):
    """End-to-end: CMS CSV with a bare 010001 -> bronze file has facility_id == '010001'."""
    config_path = _hospital_info_config(
        tmp_path,
        "Facility ID,Facility Name,State,Hospital Type,Hospital overall rating,Extra Column\n"
        "010001,SOUTHEAST HEALTH MEDICAL CENTER,AL,Acute Care Hospitals,4,x\n"
        "010005,MARSHALL MEDICAL CENTERS,AL,Acute Care Hospitals,Not Available,y\n",
    )
    results = _run_with_project_root(tmp_path, lambda: load_source(config_path))

    df = results["cms_hospital_info_test"]
    assert df["facility_id"].iloc[0] == "010001"

    landed = pd.read_csv(tmp_path / "data" / "bronze" / "cms_hospital_info.csv", dtype={"facility_id": str})
    assert landed["facility_id"].iloc[0] == "010001"
    assert (landed["facility_id"].str.len() == 6).all()
    # only the declared columns are kept, in config order
    assert list(landed.columns) == ["facility_id", "facility_name", "state", "hospital_type", "hospital_overall_rating"]


def test_missing_text_values_stay_empty_not_nan_string(tmp_path):
    config_path = _hospital_info_config(
        tmp_path,
        "Facility ID,Facility Name,State,Hospital Type,Hospital overall rating\n"
        "010001,SOUTHEAST HEALTH MEDICAL CENTER,AL,Acute Care Hospitals,\n",
    )
    _run_with_project_root(tmp_path, lambda: load_source(config_path))
    text = (tmp_path / "data" / "bronze" / "cms_hospital_info.csv").read_text()
    assert "nan" not in text.lower()


def test_renamed_column_fails_validation(tmp_path):
    """A new CMS release that renames a column stops the run before anything is written."""
    config_path = _hospital_info_config(
        tmp_path,
        "Facility ID,Facility Name,State,Hospital Category,Hospital overall rating\n"
        "010001,SOUTHEAST HEALTH MEDICAL CENTER,AL,Acute Care Hospitals,4\n",
    )
    with pytest.raises(ValidationFailedError) as excinfo:
        _run_with_project_root(tmp_path, lambda: load_source(config_path))
    assert any("hospital_type" in failure for failure in excinfo.value.failures)
    assert not (tmp_path / "data" / "bronze" / "cms_hospital_info.csv").exists()


# --- Validation engine -------------------------------------------------------


def test_check_unique_detects_duplicates():
    df = pd.DataFrame({"a": [1, 1, 2], "b": ["x", "x", "y"]})
    result = check_unique(df, ["a", "b"])
    assert result.passed is False
    assert result.failure_count == 1


def test_check_not_null_passes_on_clean_data():
    df = pd.DataFrame({"a": [1, 2, 3]})
    result = check_not_null(df, ["a"])
    assert result.passed is True


def test_check_not_null_reports_missing_column():
    df = pd.DataFrame({"a": [1, 2, 3]})
    result = check_not_null(df, ["missing_col"])
    assert result.passed is False
    assert result.failure_count == -1


def test_check_row_count_min():
    df = pd.DataFrame({"a": range(5)})
    assert check_row_count_min(df, 5).passed is True
    assert check_row_count_min(df, 6).passed is False


def test_check_range_flags_out_of_bounds():
    df = pd.DataFrame({"score": [10, 50, 150, -5]})
    result = check_range(df, "score", 0, 100)
    assert result.passed is False
    assert result.failure_count == 2


def test_source_config_error_on_missing_file(tmp_path):
    with pytest.raises(SourceConfigError):
        load_source_config(tmp_path / "does_not_exist.yml")


def test_validation_failure_halts_by_default(tmp_path):
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "bad.csv").write_text("facility_id,score\n1,200\n")

    config = {
        "source": "bad_source",
        "file": "data/raw/bad.csv",
        "output": "data/bronze/bad.csv",
        "key": ["facility_id"],
        "schema": {
            "facility_id": {"type": "string", "required": True},
            "score": {"type": "float", "required": True, "min": 0, "max": 100},
        },
        "validation": [{"row_count_min": 10}],
    }
    config_path = tmp_path / "bad_source.yml"
    config_path.write_text(yaml.safe_dump(config, sort_keys=False))

    with pytest.raises(ValidationFailedError):
        _run_with_project_root(tmp_path, lambda: load_source(config_path, halt_on_failure=True))
