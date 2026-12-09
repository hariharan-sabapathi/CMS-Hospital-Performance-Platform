"""Exception types raised by the ingestion steps."""

from __future__ import annotations


class CmsPlatformError(Exception):
    """Base class for all project errors."""


class SourceConfigError(CmsPlatformError):
    """A source YAML config is missing, malformed, or references a missing file."""


class ValidationFailedError(CmsPlatformError):
    """One or more required data-validation checks failed."""

    def __init__(self, message: str, failures: list[str]):
        super().__init__(message)
        self.failures = failures


class CmsCatalogError(CmsPlatformError):
    """The CMS catalog did not return the metadata or file the pipeline needs."""
