"""
Project paths and the two CMS datasets the pipeline reads.

Every module resolves paths through this file instead of hard-coding them.
Paths are relative to the project root, so the same code works on a laptop
and inside the Airflow container (where the project is mounted at
/opt/airflow/project).
"""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
STANDARDIZED_DIR = PROJECT_ROOT / "data" / "standardized"
BRONZE_DIR = PROJECT_ROOT / "data" / "bronze"

SOURCE_CONFIG_DIR = PROJECT_ROOT / "src" / "cms_platform" / "config" / "sources"

# CMS Provider Data Catalog: one metadata record per dataset.
# The dataset ID is the last part of each dataset page's web address,
# for example https://data.cms.gov/provider-data/dataset/xubh-q36u
CMS_METASTORE_URL = "https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/{dataset_id}"

# dataset ID -> short name and the file name the loader configs expect in data/raw/
CMS_DATASETS: dict[str, dict[str, str]] = {
    "xubh-q36u": {
        "name": "hospital_general_information",
        "raw_file": "hospital_general_information.csv",
    },
    "yv7e-xc69": {
        "name": "timely_and_effective_care_hospital",
        "raw_file": "timely_and_effective_care_hospital.csv",
    },
}
