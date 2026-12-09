-- ============================================================
-- 02 - SNOWFLAKE S3 STORAGE INTEGRATION
-- Purpose: Allow Snowflake to read the validated CMS files from S3
--          through an IAM role (no AWS keys stored in Snowflake)
-- Execution role: ACCOUNTADMIN
-- Before running: replace <AWS_ACCOUNT_ID>, <SNOWFLAKE_READ_ROLE_NAME>
-- and <BUCKET_NAME> (see SETUP_GUIDE.md, step 4).
-- ============================================================

USE ROLE ACCOUNTADMIN;

-- 1. Create S3 storage integration (if it does not exist)
CREATE STORAGE INTEGRATION IF NOT EXISTS CMS_S3_INT
    TYPE = EXTERNAL_STAGE
    STORAGE_PROVIDER = 'S3'
    ENABLED = TRUE
    STORAGE_AWS_ROLE_ARN =
        'arn:aws:iam::<AWS_ACCOUNT_ID>:role/<SNOWFLAKE_READ_ROLE_NAME>'
    STORAGE_ALLOWED_LOCATIONS =
        ('s3://<BUCKET_NAME>/raw/');

-- 2. Update the role ARN to match the AWS IAM role
-- This also handles the case where the integration already exists.
ALTER STORAGE INTEGRATION CMS_S3_INT
SET STORAGE_AWS_ROLE_ARN =
    'arn:aws:iam::<AWS_ACCOUNT_ID>:role/<SNOWFLAKE_READ_ROLE_NAME>';

-- 3. Grant application role permission to use the integration
-- (03_stage_and_raw_tables.sql creates the stage as CMS_ROLE.)
GRANT USAGE
    ON INTEGRATION CMS_S3_INT
    TO ROLE CMS_ROLE;

-- 4. Display the AWS trust values.
-- Copy STORAGE_AWS_IAM_USER_ARN and STORAGE_AWS_EXTERNAL_ID into
-- aws/snowflake-trust-policy.json (<STORAGE_AWS_IAM_USER_ARN>, <EXTERNAL_ID>).
DESC INTEGRATION CMS_S3_INT;

-- ============================================================
-- END OF 02 - SNOWFLAKE S3 STORAGE INTEGRATION
-- ============================================================
