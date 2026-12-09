"""
Read the CMS catalog metadata and download both CMS files.

Metadata first: for each dataset the pipeline reads its catalog record
(DCAT-US metadata) before touching any file. The record gives:

    modified     the date CMS last changed the data (used by check_updates.py)
    downloadURL  the current CSV link (CMS changes it with every release,
                 so it is never hard-coded)

Files are streamed to data/raw/ under the names the loader configs expect.

Usage:
    python -m cms_platform.ingest.download
"""

from __future__ import annotations

from pathlib import Path

import requests

from cms_platform.common.errors import CmsCatalogError
from cms_platform.common.logging import get_logger
from cms_platform.common.settings import CMS_DATASETS, CMS_METASTORE_URL, RAW_DIR

LOGGER = get_logger("cms_platform.ingest.download")

TIMEOUT_SECONDS = 60
CHUNK_BYTES = 1024 * 1024


def parse_metadata(dataset_id: str, record: dict) -> dict[str, str]:
    """Pick the fields the pipeline needs out of one catalog record."""
    modified = record.get("modified")
    distributions = record.get("distribution") or []
    csv_urls = [
        d.get("downloadURL")
        for d in distributions
        if d.get("downloadURL") and str(d.get("mediaType", "text/csv")) == "text/csv"
    ]
    if not modified:
        raise CmsCatalogError(f"Catalog record for {dataset_id} has no 'modified' date")
    if not csv_urls:
        raise CmsCatalogError(f"Catalog record for {dataset_id} has no CSV downloadURL")
    return {
        "dataset_id": dataset_id,
        "dataset_name": CMS_DATASETS[dataset_id]["name"],
        "title": record.get("title", ""),
        "modified": modified,
        "download_url": csv_urls[0],
    }


def fetch_metadata(dataset_id: str) -> dict[str, str]:
    """Read one dataset's catalog record from data.cms.gov."""
    url = CMS_METASTORE_URL.format(dataset_id=dataset_id)
    response = requests.get(url, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return parse_metadata(dataset_id, response.json())


def fetch_all_metadata() -> list[dict[str, str]]:
    return [fetch_metadata(dataset_id) for dataset_id in CMS_DATASETS]


def download_file(url: str, destination: Path) -> int:
    """Stream a file to disk (via a .part file, so a failed download never leaves a half file)."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    size = 0
    with requests.get(url, stream=True, timeout=TIMEOUT_SECONDS) as response:
        response.raise_for_status()
        with partial.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=CHUNK_BYTES):
                handle.write(chunk)
                size += len(chunk)

    # Quick sanity check before the loader runs: a CMS CSV starts with "Facility ID".
    with partial.open("r", encoding="utf-8-sig") as handle:
        header = handle.readline()
    if size == 0 or "Facility ID" not in header:
        partial.unlink(missing_ok=True)
        raise CmsCatalogError(f"{url} did not return a CMS CSV file (first line: {header[:80]!r})")

    partial.replace(destination)
    return size


def download_all(metadata: list[dict[str, str]] | None = None) -> list[Path]:
    """Download every dataset. Uses metadata already read by check_updates when given."""
    metadata = metadata or fetch_all_metadata()
    paths = []
    for item in metadata:
        destination = RAW_DIR / CMS_DATASETS[item["dataset_id"]]["raw_file"]
        size = download_file(item["download_url"], destination)
        LOGGER.info(
            "Downloaded %s (%s, modified %s): %.1f MB -> %s",
            item["title"], item["dataset_id"], item["modified"], size / 1_000_000, destination,
        )
        paths.append(destination)
    return paths


def main() -> None:
    download_all()


if __name__ == "__main__":
    main()
