"""Tests for the change-detection logic and catalog parsing (no network, no Snowflake)."""

from __future__ import annotations

from datetime import date

import pytest

from cms_platform.common.errors import CmsCatalogError
from cms_platform.ingest.check_updates import needs_reload
from cms_platform.ingest.download import parse_metadata

CATALOG = {"xubh-q36u": "2026-10-26", "yv7e-xc69": "2026-10-19"}


def test_first_run_with_no_load_state_reloads():
    assert needs_reload(CATALOG, {}) is True


def test_nothing_changed_skips():
    loaded = {"xubh-q36u": date(2026, 10, 26), "yv7e-xc69": date(2026, 10, 19)}
    assert needs_reload(CATALOG, loaded) is False


def test_one_dataset_newer_reloads():
    loaded = {"xubh-q36u": date(2026, 10, 26), "yv7e-xc69": date(2026, 7, 9)}
    assert needs_reload(CATALOG, loaded) is True


def test_one_dataset_never_loaded_reloads():
    assert needs_reload(CATALOG, {"xubh-q36u": date(2026, 10, 26)}) is True


def test_dates_stored_as_text_are_compared_as_dates():
    assert needs_reload(CATALOG, {"xubh-q36u": "2026-10-26", "yv7e-xc69": "2026-10-19"}) is False


def test_parse_metadata_reads_modified_and_download_url():
    record = {
        "title": "Hospital General Information",
        "modified": "2026-10-26",
        "distribution": [{"downloadURL": "https://data.cms.gov/x/Hospital_General_Information.csv", "mediaType": "text/csv"}],
    }
    meta = parse_metadata("xubh-q36u", record)
    assert meta["modified"] == "2026-10-26"
    assert meta["download_url"].endswith("Hospital_General_Information.csv")
    assert meta["dataset_name"] == "hospital_general_information"


def test_parse_metadata_without_download_url_fails():
    with pytest.raises(CmsCatalogError):
        parse_metadata("xubh-q36u", {"modified": "2026-10-26", "distribution": []})
