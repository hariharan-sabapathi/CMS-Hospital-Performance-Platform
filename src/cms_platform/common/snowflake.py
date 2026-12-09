"""
Snowflake connection with key-pair login, built from environment variables.

Used by the steps that run as plain Python, inside or outside Airflow:
check_updates.py reads RAW.CMS_LOAD_STATE, and record_load_state() writes it.

Environment variables (see .env.example):
    SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_PRIVATE_KEY_PATH,
    SNOWFLAKE_ROLE, SNOWFLAKE_WAREHOUSE, SNOWFLAKE_DATABASE
"""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization

from cms_platform.common.settings import PROJECT_ROOT

REQUIRED_VARS = ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PRIVATE_KEY_PATH")


def _private_key_bytes(path: str) -> bytes:
    """Read the PKCS#8 private key file and return it in the DER form the connector expects."""
    key_path = Path(path)
    if not key_path.is_absolute():
        key_path = PROJECT_ROOT / key_path
    with key_path.open("rb") as handle:
        key = serialization.load_pem_private_key(handle.read(), password=None)
    return key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


def get_connection():
    """Open a Snowflake connection as the service user (CMS_SVC by default), schema RAW."""
    import snowflake.connector  # imported here so unit tests don't need the connector

    missing = [name for name in REQUIRED_VARS if not os.environ.get(name)]
    if missing:
        raise RuntimeError(f"Missing environment variables for Snowflake: {missing}. See .env.example.")

    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        private_key=_private_key_bytes(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"]),
        role=os.environ.get("SNOWFLAKE_ROLE", "CMS_ROLE"),
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE", "CMS_WH"),
        database=os.environ.get("SNOWFLAKE_DATABASE", "CMS_DB"),
        schema="RAW",
    )
