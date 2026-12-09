-- =====================================================================
-- 03 - SNOWFLAKE FILE FORMAT, STAGE AND RAW TABLES
-- Purpose: Prepare the RAW schema for the validated CMS CSV files
-- Database: CMS_DB
-- Schema: RAW
-- Execution role: CMS_ROLE
-- Before running: replace <BUCKET_NAME>.
-- Safe to run again: every object uses IF NOT EXISTS.
-- =====================================================================

-- 1. Set execution context
USE ROLE CMS_ROLE;
USE WAREHOUSE CMS_WH;
USE DATABASE CMS_DB;
USE SCHEMA RAW;

-- =====================================================================
-- 2. CSV FILE FORMAT
-- The loader writes one header line and quotes text that contains commas.
-- Empty fields load as NULL.
-- =====================================================================

CREATE FILE FORMAT IF NOT EXISTS CMS_CSV
    TYPE = CSV
    SKIP_HEADER = 1
    FIELD_OPTIONALLY_ENCLOSED_BY = '"'
    EMPTY_FIELD_AS_NULL = TRUE
    NULL_IF = ('')
    ENCODING = 'UTF8';

DESC FILE FORMAT CMS_CSV;

-- =====================================================================
-- 3. EXTERNAL STAGE
-- Points at s3://<BUCKET_NAME>/raw/ through the storage integration
-- from step 02. Airflow uploads files to:
--   raw/<table>/date=<YYYY-MM-DD>/<table>.csv
-- =====================================================================

CREATE STAGE IF NOT EXISTS CMS_STAGE
    URL = 's3://hari-cms-hospital-performance/raw/'
    STORAGE_INTEGRATION = CMS_S3_INT
    FILE_FORMAT = CMS_CSV;

DESC STAGE CMS_STAGE;

-- =====================================================================
-- 4. RAW TABLES
-- Every column is VARCHAR, hospital IDs included, so an ID such as
-- 010001 keeps its leading zero. dbt casts types in staging.
-- Column order matches the loader configs in
-- src/cms_platform/config/sources/*.yml.
-- SOURCE_FILE and LOADED_AT are added by COPY INTO on every row.
-- =====================================================================

-- Hospital General Information (one row per hospital)
CREATE TABLE IF NOT EXISTS CMS_HOSPITAL_INFO (
    FACILITY_ID                       VARCHAR,
    FACILITY_NAME                     VARCHAR,
    ADDRESS                           VARCHAR,
    CITY                              VARCHAR,
    STATE                             VARCHAR,
    ZIP_CODE                          VARCHAR,
    COUNTY                            VARCHAR,
    TELEPHONE_NUMBER                  VARCHAR,
    HOSPITAL_TYPE                     VARCHAR,
    HOSPITAL_OWNERSHIP                VARCHAR,
    EMERGENCY_SERVICES                VARCHAR,
    HOSPITAL_OVERALL_RATING           VARCHAR,
    HOSPITAL_OVERALL_RATING_FOOTNOTE  VARCHAR,
    SOURCE_FILE                       VARCHAR,
    LOADED_AT                         TIMESTAMP_LTZ
);

-- Emergency Department measures (one row per hospital per measure)
CREATE TABLE IF NOT EXISTS CMS_ED_MEASURES (
    FACILITY_ID      VARCHAR,
    MEASURE_ID       VARCHAR,
    MEASURE_NAME     VARCHAR,
    START_DATE       VARCHAR,
    END_DATE         VARCHAR,
    SCORE_NUMERIC    VARCHAR,
    SCORE_RAW        VARCHAR,
    SCORE_AVAILABLE  VARCHAR,
    SAMPLE_SIZE      VARCHAR,
    FOOTNOTE         VARCHAR,
    SOURCE_FILE      VARCHAR,
    LOADED_AT        TIMESTAMP_LTZ
);

-- =====================================================================
-- 5. LOAD STATE
-- One row per dataset per successful pipeline run. The first Airflow
-- task compares the CMS catalog's `modified` date with the latest
-- CMS_MODIFIED here, and skips the run when nothing changed.
-- =====================================================================

CREATE TABLE IF NOT EXISTS CMS_LOAD_STATE (
    DATASET_ID    VARCHAR,
    DATASET_NAME  VARCHAR,
    CMS_MODIFIED  DATE,
    LOADED_AT     TIMESTAMP_LTZ,
    DAG_RUN_ID    VARCHAR
);

-- =====================================================================
-- 6. VERIFY
-- =====================================================================

SHOW FILE FORMATS IN SCHEMA CMS_DB.RAW;

SHOW TABLES IN SCHEMA CMS_DB.RAW;

SHOW GRANTS TO ROLE CMS_ROLE;

-- Returns no rows (and no error) while the bucket is empty.
-- An "access denied" error means the AWS trust policy needs fixing
-- (SETUP_GUIDE.md, step 4.4).
LIST @RAW.CMS_STAGE;

-- =====================================================================
-- END OF 03
-- =====================================================================
