"""
Keep the Emergency Department rows of Timely and Effective Care and clean them.

The CMS file covers every condition (sepsis, colonoscopy, cataract surgery,
and more). This step keeps only Condition == "Emergency Department" and
writes data/standardized/ed_measures_standardized.csv for the loader.

Cleaning rules:
  - every column is read as text, so hospital IDs keep their leading zeros
  - hospital IDs are left-padded to 6 characters
  - minute and percentage measures get a numeric score; "Not Available",
    "N/A" and empty values become NULL, with score_available = False
  - EDV (ER volume) keeps its text value: low, medium, high, very high
  - dates MM/DD/YYYY become YYYY-MM-DD

Usage:
    python -m cms_platform.ingest.standardize_ed
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from cms_platform.common.logging import get_logger
from cms_platform.common.settings import CMS_DATASETS, RAW_DIR, STANDARDIZED_DIR

LOGGER = get_logger("cms_platform.ingest.standardize_ed")

ED_CONDITION = "Emergency Department"
NUMERIC_MEASURES = {"OP_18a", "OP_18b", "OP_18c", "OP_18d", "OP_22", "OP_23"}
NOT_AVAILABLE = {"Not Available", "N/A", ""}

INPUT_FILE = RAW_DIR / CMS_DATASETS["yv7e-xc69"]["raw_file"]
OUTPUT_FILE = STANDARDIZED_DIR / "ed_measures_standardized.csv"

OUTPUT_COLUMNS = [
    "facility_id", "measure_id", "measure_name", "start_date", "end_date",
    "score_numeric", "score_raw", "score_available", "sample_size", "footnote",
]


def standardize(raw: pd.DataFrame) -> pd.DataFrame:
    """Filter to ED rows and apply the cleaning rules. `raw` must be read with dtype=str."""
    ed = raw[raw["Condition"] == ED_CONDITION].copy()

    score = ed["Score"].fillna("").str.strip()
    available = ~score.isin(NOT_AVAILABLE)
    is_numeric_measure = ed["Measure ID"].isin(NUMERIC_MEASURES)

    out = pd.DataFrame(
        {
            "facility_id": ed["Facility ID"].str.strip().str.zfill(6),
            "measure_id": ed["Measure ID"].str.strip(),
            "measure_name": ed["Measure Name"].str.strip(),
            "start_date": pd.to_datetime(ed["Start Date"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d"),
            "end_date": pd.to_datetime(ed["End Date"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d"),
            "score_numeric": pd.to_numeric(score.where(available & is_numeric_measure), errors="coerce"),
            "score_raw": score,
            "score_available": available,
            "sample_size": ed["Sample"],
            "footnote": ed["Footnote"],
        }
    )
    return out[OUTPUT_COLUMNS].reset_index(drop=True)


def run(input_file: Path = INPUT_FILE, output_file: Path = OUTPUT_FILE) -> pd.DataFrame:
    raw = pd.read_csv(input_file, dtype=str, keep_default_na=False)
    result = standardize(raw)

    output_file.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_file, index=False)

    LOGGER.info("Rows read: %d", len(raw))
    LOGGER.info("Emergency Department rows kept: %d (other conditions dropped: %d)", len(result), len(raw) - len(result))
    LOGGER.info("Hospitals: %d", result["facility_id"].nunique())
    LOGGER.info("Values not available: %d", int((~result["score_available"]).sum()))
    LOGGER.info("Wrote %s", output_file)
    return result


def main() -> None:
    run()


if __name__ == "__main__":
    main()
