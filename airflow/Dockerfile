FROM apache/airflow:2.11.2-python3.11

USER airflow

# Airflow providers (Snowflake for COPY INTO, Amazon for the S3 upload) and the
# project's Python libraries, pinned by Airflow's official constraints file so
# they match this Airflow version.
RUN pip install --no-cache-dir \
    "apache-airflow==2.11.2" \
    apache-airflow-providers-snowflake \
    apache-airflow-providers-amazon \
    pandas \
    pyyaml \
    requests \
    cryptography \
    snowflake-connector-python \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.11.2/constraints-3.11.txt"

# dbt gets its own virtual environment so its libraries can't clash with Airflow's.
# (PIP_USER=false is needed because the Airflow image turns on "pip --user" by default.)
RUN python -m venv /home/airflow/dbt_venv \
 && PIP_USER=false /home/airflow/dbt_venv/bin/pip install --no-cache-dir \
    "dbt-core~=1.12.0" \
    "dbt-snowflake~=1.12.0"

ENV DBT_BIN=/home/airflow/dbt_venv/bin/dbt

USER root

# git is needed by "dbt deps" (dbt_utils is installed from GitHub).
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

USER airflow
