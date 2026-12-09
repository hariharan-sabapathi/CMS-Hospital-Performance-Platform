-- =====================================================================
-- 04 - VALIDATION QUERIES
-- Purpose: Read-only checks to run by hand after a pipeline run
-- Database: CMS_DB
-- Execution role: CMS_ROLE
-- Nothing here changes data. Run statements one at a time, or Run All
-- and step through the result tabs.
-- =====================================================================

USE ROLE CMS_ROLE;
USE WAREHOUSE CMS_WH;
USE DATABASE CMS_DB;

-- =====================================================================
-- 1. RAW TABLES: ROWS, LATEST LOAD, SOURCE FILE
-- Expected (CMS release of Oct 2026): 5,435 hospitals, 32,585 ED rows.
-- =====================================================================

SELECT 'CMS_HOSPITAL_INFO' AS TABLE_NAME, COUNT(*) AS ROW_COUNT,
       MAX(LOADED_AT) AS LATEST_LOADED_AT, MAX(SOURCE_FILE) AS SOURCE_FILE
FROM RAW.CMS_HOSPITAL_INFO
UNION ALL
SELECT 'CMS_ED_MEASURES', COUNT(*), MAX(LOADED_AT), MAX(SOURCE_FILE)
FROM RAW.CMS_ED_MEASURES;

-- =====================================================================
-- 2. LOAD STATE HISTORY
-- One row per dataset per successful run. A run that skipped (nothing
-- changed at CMS) adds no rows.
-- =====================================================================

SELECT DATASET_ID, DATASET_NAME, CMS_MODIFIED, LOADED_AT, DAG_RUN_ID
FROM RAW.CMS_LOAD_STATE
ORDER BY LOADED_AT DESC;

-- =====================================================================
-- 3. HOSPITAL ID CHECKS
-- 3a. Every ID is 6 characters in RAW (expected: 0 rows returned)
-- =====================================================================

SELECT 'CMS_HOSPITAL_INFO' AS TABLE_NAME, FACILITY_ID
FROM RAW.CMS_HOSPITAL_INFO WHERE LENGTH(FACILITY_ID) <> 6
UNION ALL
SELECT 'CMS_ED_MEASURES', FACILITY_ID
FROM RAW.CMS_ED_MEASURES WHERE LENGTH(FACILITY_ID) <> 6;

-- 3b. IDs with a leading zero (expected: 856 hospitals). Read as numbers,
-- these would lose the zero and stop matching across the two datasets.
SELECT COUNT(*) AS IDS_WITH_LEADING_ZERO
FROM RAW.CMS_HOSPITAL_INFO
WHERE FACILITY_ID LIKE '0%';

-- 3c. Hospitals in both datasets, and in only one
SELECT
    COUNT(*)                                                   AS HOSPITALS_IN_DIM,
    COUNT_IF(IN_HOSPITAL_INFO AND HAS_ED_DATA)                 AS IN_BOTH_DATASETS,
    COUNT_IF(IN_HOSPITAL_INFO AND NOT HAS_ED_DATA)             AS HOSPITAL_INFO_ONLY,
    COUNT_IF(NOT IN_HOSPITAL_INFO AND HAS_ED_DATA)             AS ED_DATA_ONLY,
    COUNT_IF(IN_PEER_COMPARISON)                               AS COMPARED_WITH_PEERS
FROM MARTS.DIM_HOSPITAL;

-- 3d. Why hospitals are not compared (flagged, not dropped)
SELECT
    CASE
        WHEN NOT HAS_EMERGENCY_SERVICES THEN '1. no emergency services'
        WHEN NOT HAS_ED_DATA            THEN '2. emergency services, but no ED data'
        WHEN ED_VOLUME_GROUP IS NULL    THEN '3. ED data, but ER volume not available'
    END AS REASON,
    COUNT(*) AS HOSPITALS
FROM MARTS.DIM_HOSPITAL
WHERE NOT IN_PEER_COMPARISON
GROUP BY 1
ORDER BY 1;

-- =====================================================================
-- 4. ED ROWS AND "NOT AVAILABLE" VALUES
-- =====================================================================

SELECT MEASURE_ID,
       COUNT(*)                         AS ROWS_TOTAL,
       COUNT_IF(NOT SCORE_AVAILABLE)    AS NOT_AVAILABLE
FROM MARTS.FACT_ED_MEASURE
GROUP BY MEASURE_ID
ORDER BY MEASURE_ID;

-- Reporting period of each measure
SELECT MEASURE_ID, START_DATE, END_DATE
FROM MARTS.DIM_REPORTING_PERIOD
ORDER BY MEASURE_ID;

-- =====================================================================
-- 5. PEER GROUPS AND SIZES
-- Groups under 10 hospitals fall back to hospital type only.
-- =====================================================================

SELECT PEER_GROUP, PEER_GROUP_SIZE, USES_TYPE_ONLY_FALLBACK, COUNT(*) AS HOSPITALS
FROM INTERMEDIATE.INT_HOSPITAL_PEER_GROUP
GROUP BY ALL
ORDER BY HOSPITALS DESC;

-- Type + volume combinations that were too small (these use the fallback)
SELECT HOSPITAL_TYPE, ED_VOLUME_GROUP, COUNT(*) AS HOSPITALS
FROM INTERMEDIATE.INT_HOSPITAL_PEER_GROUP
GROUP BY ALL
HAVING COUNT(*) < 10
ORDER BY HOSPITAL_TYPE, ED_VOLUME_GROUP;

-- =====================================================================
-- 6. ROWS PER MART TABLE
-- =====================================================================

SELECT 'DIM_HOSPITAL' AS TABLE_NAME, COUNT(*) AS ROW_COUNT FROM MARTS.DIM_HOSPITAL
UNION ALL SELECT 'DIM_MEASURE', COUNT(*) FROM MARTS.DIM_MEASURE
UNION ALL SELECT 'DIM_REPORTING_PERIOD', COUNT(*) FROM MARTS.DIM_REPORTING_PERIOD
UNION ALL SELECT 'FACT_ED_MEASURE', COUNT(*) FROM MARTS.FACT_ED_MEASURE
UNION ALL SELECT 'MART_ER_TIME_VS_PEERS', COUNT(*) FROM MARTS.MART_ER_TIME_VS_PEERS
UNION ALL SELECT 'MART_ER_TIME_BY_STATE', COUNT(*) FROM MARTS.MART_ER_TIME_BY_STATE
UNION ALL SELECT 'MART_ER_TIME_BY_HOSPITAL_TYPE', COUNT(*) FROM MARTS.MART_ER_TIME_BY_HOSPITAL_TYPE;

-- =====================================================================
-- 7. CHECK A GAP BY HAND
-- 7a. Top 10 hospitals with the largest gap vs similar hospitals (OP_18b)
-- =====================================================================

SELECT CCN, HOSPITAL_NAME, STATE, PEER_GROUP, PEER_GROUP_SIZE,
       HOSPITAL_VALUE, PEER_MEDIAN, GAP_VS_PEERS, MINUTES_FASTER_IF_MATCHED_PEERS
FROM MARTS.MART_ER_TIME_VS_PEERS
WHERE MEASURE_ID = 'OP_18b'
ORDER BY GAP_VS_PEERS DESC
LIMIT 10;

-- 7b. Recompute one peer median straight from staging. It must equal
-- PEER_MEDIAN in 7a for every hospital in that peer group.
SELECT P.PEER_GROUP, MEDIAN(S.REPORTED_VALUE) AS PEER_MEDIAN_RECOMPUTED, COUNT(*) AS PEERS_WITH_VALUE
FROM STAGING.STG_ED__THROUGHPUT S
JOIN INTERMEDIATE.INT_HOSPITAL_PEER_GROUP P ON S.CCN = P.CCN
WHERE S.MEASURE_ID = 'OP_18b'
  AND S.REPORTED_VALUE IS NOT NULL
  AND P.PEER_GROUP = 'Acute Care Hospitals · very high'
GROUP BY P.PEER_GROUP;

-- =====================================================================
-- 8. KEY FINDINGS (the numbers in README.md)
-- 8a. States with the longest and shortest median time in the ER
--     (OP_18b, states with at least 10 hospitals compared)
-- =====================================================================

SELECT STATE, HOSPITALS_COMPARED, MEDIAN_VALUE, P25_VALUE, P75_VALUE, PCT_SLOWER_THAN_PEERS
FROM MARTS.MART_ER_TIME_BY_STATE
WHERE MEASURE_ID = 'OP_18b' AND HOSPITALS_COMPARED >= 10
ORDER BY MEDIAN_VALUE DESC;

-- 8b. By hospital type and ER volume group (OP_18b)
SELECT BREAKDOWN, HOSPITAL_TYPE, ED_VOLUME_GROUP, HOSPITALS_COMPARED, MEDIAN_VALUE, P25_VALUE, P75_VALUE
FROM MARTS.MART_ER_TIME_BY_HOSPITAL_TYPE
WHERE MEASURE_ID = 'OP_18b' AND BREAKDOWN IN ('hospital type', 'hospital type + ER volume')
ORDER BY BREAKDOWN, HOSPITAL_TYPE, MEDIAN_VALUE;

-- 8c. Minutes faster if each slower hospital matched similar hospitals
SELECT MEASURE_ID,
       COUNT(*)                                                         AS HOSPITALS_COMPARED,
       COUNT_IF(IS_SLOWER_THAN_PEERS)                                   AS SLOWER_THAN_PEERS,
       MEDIAN(IFF(IS_SLOWER_THAN_PEERS, MINUTES_FASTER_IF_MATCHED_PEERS, NULL)) AS MEDIAN_MINUTES_FASTER_IF_SLOWER,
       MAX(MINUTES_FASTER_IF_MATCHED_PEERS)                             AS LARGEST_MINUTES_FASTER
FROM MARTS.MART_ER_TIME_VS_PEERS
WHERE UNIT = 'minutes'
GROUP BY MEASURE_ID
ORDER BY MEASURE_ID;

-- 8d. Which patient group spends longest in the ER (median across hospitals)
SELECT MEASURE_ID, MEASURE_SHORT_NAME, COUNT(*) AS HOSPITALS, MEDIAN(HOSPITAL_VALUE) AS MEDIAN_MINUTES
FROM MARTS.MART_ER_TIME_VS_PEERS
WHERE UNIT = 'minutes'
GROUP BY ALL
ORDER BY MEDIAN_MINUTES DESC;

-- =====================================================================
-- END OF 04
-- =====================================================================
