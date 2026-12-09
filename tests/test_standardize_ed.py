"""Tests for the Emergency Department standardization step (tiny fixture, no network)."""

from __future__ import annotations

import pandas as pd

from cms_platform.ingest.standardize_ed import OUTPUT_COLUMNS, run, standardize

HEADER = (
    '"Facility ID","Facility Name","Address","City/Town","State","ZIP Code","County/Parish",'
    '"Telephone Number","Condition","Measure ID","Measure Name","Score","Sample","Footnote",'
    '"Start Date","End Date"\n'
)
ROWS = [
    # leading-zero ID, ER volume group (text value)
    "010001,SOUTHEAST HEALTH,1 MAIN ST,DOTHAN,AL,36301,HOUSTON,(334) 793-8701,Emergency Department,EDV,"
    "Emergency department volume,very high,,,01/01/2024,12/31/2024",
    # minutes measure with a value
    "010001,SOUTHEAST HEALTH,1 MAIN ST,DOTHAN,AL,36301,HOUSTON,(334) 793-8701,Emergency Department,OP_18b,"
    "Median time in the ED,217,395,,01/01/2025,12/31/2025",
    # "Not Available" score
    "010001,SOUTHEAST HEALTH,1 MAIN ST,DOTHAN,AL,36301,HOUSTON,(334) 793-8701,Emergency Department,OP_18c,"
    "Median time in the ED (psychiatric),Not Available,Not Available,1,01/01/2025,12/31/2025",
    # percentage measure
    "450002,TEXAS HOSPITAL,2 MAIN ST,AUSTIN,TX,78701,TRAVIS,(512) 555-0100,Emergency Department,OP_22,"
    "Left before being seen,2,61234,,01/01/2024,12/31/2024",
    # another condition: must be dropped
    "010001,SOUTHEAST HEALTH,1 MAIN ST,DOTHAN,AL,36301,HOUSTON,(334) 793-8701,Sepsis Care,SEP_1,"
    "Sepsis bundle,61,100,,01/01/2025,12/31/2025",
]


def _write_fixture(tmp_path):
    path = tmp_path / "timely_and_effective_care_hospital.csv"
    path.write_text(HEADER + "\n".join(ROWS) + "\n")
    return path


def test_keeps_only_emergency_department_rows(tmp_path):
    raw = pd.read_csv(_write_fixture(tmp_path), dtype=str, keep_default_na=False)
    result = standardize(raw)
    assert len(result) == 4
    assert "SEP_1" not in set(result["measure_id"])
    assert list(result.columns) == OUTPUT_COLUMNS


def test_leading_zero_id_survives(tmp_path):
    output = tmp_path / "out.csv"
    run(_write_fixture(tmp_path), output)
    written = pd.read_csv(output, dtype={"facility_id": str})
    assert "010001" in set(written["facility_id"])
    assert (written["facility_id"].str.len() == 6).all()


def test_not_available_becomes_null_with_flag(tmp_path):
    raw = pd.read_csv(_write_fixture(tmp_path), dtype=str, keep_default_na=False)
    result = standardize(raw).set_index("measure_id")
    assert pd.isna(result.loc["OP_18c", "score_numeric"])
    assert not result.loc["OP_18c", "score_available"]
    assert result.loc["OP_18c", "score_raw"] == "Not Available"


def test_numeric_scores_and_er_volume_text(tmp_path):
    raw = pd.read_csv(_write_fixture(tmp_path), dtype=str, keep_default_na=False)
    result = standardize(raw).set_index("measure_id")
    assert result.loc["OP_18b", "score_numeric"] == 217
    assert result.loc["OP_22", "score_numeric"] == 2
    # EDV is a category: no number, but the text value is kept and counts as available
    assert pd.isna(result.loc["EDV", "score_numeric"])
    assert result.loc["EDV", "score_raw"] == "very high"
    assert result.loc["EDV", "score_available"]


def test_dates_are_iso_format(tmp_path):
    raw = pd.read_csv(_write_fixture(tmp_path), dtype=str, keep_default_na=False)
    result = standardize(raw).set_index("measure_id")
    assert result.loc["OP_18b", "start_date"] == "2025-01-01"
    assert result.loc["EDV", "end_date"] == "2024-12-31"
