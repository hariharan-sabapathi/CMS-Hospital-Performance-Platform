"""
Decide whether CMS has published new data since the last successful load.

For each dataset, the catalog's `modified` date is compared with the latest
CMS_MODIFIED recorded in RAW.CMS_LOAD_STATE. The run continues if EITHER
dataset is newer, or if nothing has been loaded yet. Both datasets are then
reloaded, so they always come from the same CMS refresh.

record_load_state() writes one row per dataset after a fully successful run.
It is the last task in the DAG, so a run that fails part-way is retried in
full next time.

Usage:
    python -m cms_platform.ingest.check_updates                 # needs Snowflake (.env)
    python -m cms_platform.ingest.check_updates --catalog-only  # just print the catalog dates
"""

from __future__ import annotations

import argparse
from datetime import date

from cms_platform.common.logging import get_logger
from cms_platform.ingest.download import fetch_all_metadata

LOGGER = get_logger("cms_platform.ingest.check_updates")

LAST_LOADED_SQL = """
    SELECT DATASET_ID, MAX(CMS_MODIFIED)
    FROM RAW.CMS_LOAD_STATE
    GROUP BY DATASET_ID
"""

INSERT_STATE_SQL = """
    INSERT INTO RAW.CMS_LOAD_STATE (DATASET_ID, DATASET_NAME, CMS_MODIFIED, LOADED_AT, DAG_RUN_ID)
    VALUES (%s, %s, %s, CURRENT_TIMESTAMP(), %s)
"""


def _as_date(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def needs_reload(catalog_modified: dict[str, str], last_loaded: dict[str, object]) -> bool:
    """True if any dataset was never loaded, or CMS changed it after the last load."""
    for dataset_id, modified in catalog_modified.items():
        loaded = _as_date(last_loaded.get(dataset_id))
        if loaded is None or _as_date(modified) > loaded:
            return True
    return False


def get_last_loaded() -> dict[str, object]:
    """Latest CMS_MODIFIED per dataset from RAW.CMS_LOAD_STATE."""
    from cms_platform.common.snowflake import get_connection

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(LAST_LOADED_SQL)
        return {row[0]: row[1] for row in cur.fetchall()}


def report(metadata: list[dict[str, str]], last_loaded: dict[str, object]) -> None:
    for item in metadata:
        LOGGER.info(
            "%s (%s): CMS modified %s, last loaded %s",
            item["title"], item["dataset_id"], item["modified"], last_loaded.get(item["dataset_id"]) or "never",
        )


def check_for_updates() -> tuple[bool, list[dict[str, str]]]:
    """Read the catalog and the load state. Returns (reload needed?, catalog metadata)."""
    metadata = fetch_all_metadata()
    last_loaded = get_last_loaded()
    report(metadata, last_loaded)
    reload = needs_reload({m["dataset_id"]: m["modified"] for m in metadata}, last_loaded)
    LOGGER.info("New CMS data: %s", "yes, reloading" if reload else "no, skipping this run")
    return reload, metadata


def record_load_state(metadata: list[dict[str, str]], dag_run_id: str) -> None:
    """Write one RAW.CMS_LOAD_STATE row per dataset with the `modified` date just loaded."""
    from cms_platform.common.snowflake import get_connection

    rows = [(m["dataset_id"], m["dataset_name"], m["modified"], dag_run_id) for m in metadata]
    with get_connection() as conn, conn.cursor() as cur:
        for row in rows:
            cur.execute(INSERT_STATE_SQL, row)
            LOGGER.info("Recorded load state: %s modified %s (run %s)", row[0], row[2], row[3])


def main() -> None:
    parser = argparse.ArgumentParser(description="Check whether CMS published new data.")
    parser.add_argument("--catalog-only", action="store_true", help="Print the catalog dates without Snowflake.")
    args = parser.parse_args()
    if args.catalog_only:
        report(fetch_all_metadata(), {})
    else:
        check_for_updates()


if __name__ == "__main__":
    main()
