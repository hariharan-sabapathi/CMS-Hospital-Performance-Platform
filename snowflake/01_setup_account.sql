-- ============================================================
-- 01 - SNOWFLAKE ACCOUNT SETUP
-- Purpose: Create the warehouse, database, RAW schema, application
--          role, service user, and a resource monitor
-- Execution role: ACCOUNTADMIN
-- Safe to run again: every statement uses IF NOT EXISTS or
-- only re-applies grants.
-- Before running: replace <PUBLIC_KEY> with the one-line public key
-- printed by: python scripts/generate_snowflake_keypair.py
-- ============================================================

USE ROLE ACCOUNTADMIN;

-- 1. Create warehouse (X-Small, suspends after 60 seconds idle)
CREATE WAREHOUSE IF NOT EXISTS CMS_WH
    WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE;

-- 2. Create database
CREATE DATABASE IF NOT EXISTS CMS_DB;

-- 3. Create RAW schema
-- (dbt creates STAGING, INTERMEDIATE, MARTS and SEEDS by itself.)
CREATE SCHEMA IF NOT EXISTS CMS_DB.RAW;

-- 4. Create application role
CREATE ROLE IF NOT EXISTS CMS_ROLE;

-- 5. Grant application role to SYSADMIN
GRANT ROLE CMS_ROLE TO ROLE SYSADMIN;

-- 6. Grant warehouse permissions
GRANT USAGE, OPERATE
    ON WAREHOUSE CMS_WH
    TO ROLE CMS_ROLE;

-- 7. Grant database permissions
-- CREATE SCHEMA lets dbt create its own schemas.
GRANT USAGE, CREATE SCHEMA
    ON DATABASE CMS_DB
    TO ROLE CMS_ROLE;

-- 8. Grant read/write on the RAW schema
GRANT ALL PRIVILEGES
    ON SCHEMA CMS_DB.RAW
    TO ROLE CMS_ROLE;

-- 9. Grant permissions on existing tables
GRANT ALL PRIVILEGES
    ON ALL TABLES IN SCHEMA CMS_DB.RAW
    TO ROLE CMS_ROLE;

-- 10. Grant permissions on future tables
GRANT ALL PRIVILEGES
    ON FUTURE TABLES IN SCHEMA CMS_DB.RAW
    TO ROLE CMS_ROLE;

-- 11. Create service user (key-pair login only, no password)
CREATE USER IF NOT EXISTS CMS_SVC
    TYPE = SERVICE
    DEFAULT_ROLE = CMS_ROLE
    DEFAULT_WAREHOUSE = CMS_WH
    DEFAULT_NAMESPACE = CMS_DB.RAW
    RSA_PUBLIC_KEY = '<PUBLIC_KEY>';

-- 12. Assign application role to service user
GRANT ROLE CMS_ROLE TO USER CMS_SVC;

-- 13. Set service user defaults (also applies if the user already existed)
ALTER USER CMS_SVC SET
    DEFAULT_ROLE = CMS_ROLE
    DEFAULT_WAREHOUSE = CMS_WH
    DEFAULT_NAMESPACE = CMS_DB.RAW;

-- 14. Resource monitor: notify at 80% and suspend the warehouse at 100%
-- of a monthly credit quota. Adjust CREDIT_QUOTA to your budget.
CREATE RESOURCE MONITOR IF NOT EXISTS CMS_MONITOR
    WITH CREDIT_QUOTA = 10
    FREQUENCY = MONTHLY
    START_TIMESTAMP = IMMEDIATELY
    TRIGGERS
        ON 80 PERCENT DO NOTIFY
        ON 100 PERCENT DO SUSPEND;

ALTER WAREHOUSE CMS_WH SET RESOURCE_MONITOR = CMS_MONITOR;

-- ============================================================
-- VERIFICATION
-- Run these statements to verify the created resources.
-- ============================================================

SHOW WAREHOUSES LIKE 'CMS_WH';

SHOW DATABASES LIKE 'CMS_DB';

SHOW SCHEMAS IN DATABASE CMS_DB;

SHOW ROLES LIKE 'CMS_ROLE';

SHOW USERS LIKE 'CMS_SVC';

SHOW RESOURCE MONITORS LIKE 'CMS_MONITOR';

-- ============================================================
-- END OF 01 - SNOWFLAKE ACCOUNT SETUP
-- ============================================================
