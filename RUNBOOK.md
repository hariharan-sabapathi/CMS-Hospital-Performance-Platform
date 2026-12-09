# RUNBOOK

How to detect and fix problems in the CMS Hospital Performance Platform:
`data.cms.gov (catalog → download) → standardize → validate → S3 → Snowflake COPY INTO → dbt build → load state`.

Assumed setup:

- Airflow DAG **`cms_hospital_pipeline`** (container `cms-airflow`), schedule `@monthly`,
  `max_active_runs=1`, `retries=2`, DAG parameter `force_reload` (default `false`).
- CMS datasets: Hospital General Information **`xubh-q36u`** and Timely and Effective Care –
  Hospital **`yv7e-xc69`**. Catalog record:
  `https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/<id>`.
- Local working files in `data/raw/`, `data/standardized/`, `data/bronze/` (rebuilt every run).
- S3: `s3://<BUCKET_NAME>/raw/<table>/date=<YYYY-MM-DD>/<table>.csv`.
- Snowflake: database `CMS_DB`, warehouse `CMS_WH`, role `CMS_ROLE`, service user `CMS_SVC`,
  stage `RAW.CMS_STAGE`, tables `RAW.CMS_HOSPITAL_INFO`, `RAW.CMS_ED_MEASURES`, `RAW.CMS_LOAD_STATE`.
  dbt rebuilds `STAGING`, `INTERMEDIATE` (views) and `MARTS` (tables) on every run.

Queries below assume this context in a Snowsight worksheet:

```sql
USE ROLE CMS_ROLE; USE WAREHOUSE CMS_WH; USE DATABASE CMS_DB;
```

Container commands assume the project folder as the working directory.

---

## 1. Download failed

### Detect

`download_cms_files` (or `check_for_updates`) is red after its 2 retries. The log shows one of:

| Log message | Meaning |
|---|---|
| `ConnectionError`, `ReadTimeout`, `503 Server Error` | data.cms.gov is down or slow |
| `404 Client Error` on `.../metastore/schemas/dataset/items/<id>` | The dataset ID changed or the dataset was retired |
| `404 Client Error` on a `.../resources/...csv` link | The file link changed between the catalog read and the download (CMS published again mid-run) |
| `CmsCatalogError: ... has no CSV downloadURL` / `has no 'modified' date` | The catalog record changed shape |
| `CmsCatalogError: ... did not return a CMS CSV file` | The link returned an error page instead of the CSV |

Check the catalog by hand:

```bash
python -m cms_platform.ingest.check_updates --catalog-only
```

### Fix

- **Site down or slow:** nothing to fix in the code. Trigger the DAG again later. Nothing was
  uploaded or loaded, and `CMS_LOAD_STATE` was not written, so the next run starts from scratch.
- **Link changed mid-run:** trigger the DAG again. The download links are read from the catalog on
  every run, so the new run uses the new link.
- **Dataset ID changed:** open https://data.cms.gov/provider-data/ , search the dataset name, and
  copy the new ID from the page's web address (`.../dataset/<id>`). Update `CMS_DATASETS` in
  `src/cms_platform/common/settings.py`, then trigger the DAG. `check_for_updates` treats the new
  ID as "never loaded", so the run goes ahead.

---

## 2. Validation failed in the loader

### Detect

`validate_and_land` is red. The log lists every check with `[PASS]` or `[FAIL]`, for example:

```
[FAIL] cms_hospital_info.columns_present — missing columns: ['hospital_type']
[FAIL] cms_ed.unique[facility_id,measure_id] — 4655 duplicate rows on ['facility_id', 'measure_id']
[FAIL] cms_ed.row_count_min[20000] — 312 rows (minimum required: 20000)
```

**Nothing was written to `data/bronze/`, uploaded to S3 or loaded into Snowflake.** The marts and
Power BI still show the last good data.

### Fix

Run the steps on your computer to see the problem quickly:

```bash
python -m cms_platform.ingest.download
python -m cms_platform.ingest.standardize_ed
python -m cms_platform.ingest.loader
```

| Failure | Usual cause | Fix |
|---|---|---|
| `columns_present` | CMS renamed a column header in a new release | Open `data/raw/<file>.csv`, find the new header, and update the left side of `column_map` in `src/cms_platform/config/sources/cms_hospital_info.yml`. Keep the snake_case name on the right, so Snowflake and dbt need no change |
| `columns_present` for `cms_ed` | Timely and Effective Care renamed a column (`Score`, `Measure ID`, ...) | Update the column name in `standardize_ed.py` |
| `unique[...]` on `cms_ed` | CMS now reports more than one period per measure | Check `Start Date`/`End Date` in the raw file. If CMS really publishes two periods, add `start_date` to the key in `cms_ed.yml` and to the uniqueness tests in dbt |
| `not_null[...]` | Blank IDs or names in the new file | Look at the rows: `grep ',,' data/raw/<file>.csv \| head` |
| `row_count_min[...]` | A partial or empty download, or the ED filter matched nothing (CMS renamed the `Condition` value) | Re-run the download. If the count is still low, check `Condition` values in the raw file and update `ED_CONDITION` in `standardize_ed.py` |
| `range[score_numeric]` | A negative score | Check the raw `Score` values for that measure |

Trigger the DAG again after the fix. `force_reload` is not needed, because nothing was recorded in
`CMS_LOAD_STATE`.

---

## 3. `COPY INTO` failed

### Detect

`load_raw` is red. The log shows Snowflake's error, for example:

- `Number of columns in file (14) does not match that of the corresponding table (13)`
- `Numeric value '...' is not recognized` (only `LOADED_AT` is not VARCHAR, so this is rare)
- `Insufficient privileges to operate on stage 'CMS_STAGE'`
- `Failure using stage area. Cause: [Access Denied]`

Look at the load history:

```sql
SELECT FILE_NAME, STATUS, ROW_COUNT, FIRST_ERROR_MESSAGE, FIRST_ERROR_LINE_NUMBER, LAST_LOAD_TIME
FROM TABLE(INFORMATION_SCHEMA.COPY_HISTORY(
    TABLE_NAME => 'RAW.CMS_ED_MEASURES',
    START_TIME => DATEADD('day', -1, CURRENT_TIMESTAMP())))
ORDER BY LAST_LOAD_TIME DESC;
```

Check what's in the stage for that run:

```sql
LIST @RAW.CMS_STAGE/cms_ed_measures/;
```

### Fix

- **Column count mismatch:** a column was added to a loader config but not to the RAW table (or the
  other way round). The three lists must match, in order: the `schema:` in the YAML config, the
  table in `snowflake/03_stage_and_raw_tables.sql`, and `RAW_TABLES` in `airflow/dags/cms_pipeline.py`.
  RAW is reloaded from scratch on every run, so the simplest fix is to recreate the table:
  `DROP TABLE RAW.<table>;`, add the column to its `CREATE TABLE` in script 03 (before
  `SOURCE_FILE`), and run that `CREATE TABLE` again.
- **Access denied on the stage:** the AWS trust or read policy is wrong. `LIST @RAW.CMS_STAGE;`
  reproduces it. Fix with SETUP_GUIDE.md step 4.4.
- **Insufficient privileges:** re-run `snowflake/02_storage_integration.sql` (grants USAGE on the
  integration) and `03_stage_and_raw_tables.sql`.

After fixing, clear **only `load_raw`** in the Airflow UI (task → **Clear** → include
*Downstream*). The files are already in S3, and `TRUNCATE` + `COPY INTO` is safe to repeat (§7).

---

## 4. A dbt test failed

### Detect

`dbt_build` is red. The end of the log names the failing test, for example:

```
Failure in test accepted_values_int_hospital_ed_summary_ed_volume_group__low__medium__high__very_high
  Got 1 result, configured to fail if != 0
```

`dbt build` builds each model before its downstream models and stops a model's children when its
test fails, so the marts may be from the previous run. `CMS_LOAD_STATE` was **not** updated, so the
next run will retry the load.

### Find the failing rows

Run the failing test with `--store-failures`, which saves the bad rows to a table:

```bash
docker exec -it cms-airflow bash -c "cd /opt/airflow/project/dbt && \$DBT_BIN test --select int_hospital_ed_summary --store-failures"
```

The log prints the table name (in schema `DBT_TEST__AUDIT`). Then in Snowflake:

```sql
SELECT * FROM CMS_DB.DBT_TEST__AUDIT.<test_table_name> LIMIT 50;
```

The failing test's log also ends with `compiled code at ...`: that file is the test's SQL, which you
can paste into a worksheet to see the rows. Drop the audit schema when done:
`DROP SCHEMA CMS_DB.DBT_TEST__AUDIT;`

### Common failures

| Test | What a failure means | Fix |
|---|---|---|
| `expression_is_true` `length(ccn) = 6` | A hospital ID is longer than 6 characters (new ID format) | Check `SELECT FACILITY_ID FROM RAW.CMS_HOSPITAL_INFO WHERE LENGTH(FACILITY_ID) <> 6;` and decide with the data dictionary |
| `accepted_values` on `ed_volume_group` | CMS added or renamed an ER volume group | Add it to the test values in `_intermediate.yml` and `_marts.yml` |
| `accepted_values` on `measure_id` | CMS added an ER measure | §6 |
| `unique` on `ccn` / `unique_combination_of_columns` | Duplicate rows for a hospital (or a measure reported for two periods) | Find the duplicates: `SELECT CCN, MEASURE_ID, COUNT(*) FROM STAGING.STG_ED__THROUGHPUT GROUP BY 1,2 HAVING COUNT(*) > 1;` |
| `relationships` | A fact row has no matching dimension row | Usually follows a failure above; fix that one first |

---

## 5. Source freshness warning

### Detect

The `dbt_build` log shows:

```
WARN freshness of raw.CMS_ED_MEASURES ... [WARN in 0.30s]
```

It means `MAX(LOADED_AT)` in that RAW table is more than **120 days** old. It is a warning, not an
error: the run continues.

### Fix

This is usually expected: the pipeline only reloads when CMS publishes new data, and CMS updates
these datasets a few times a year. Check when CMS last changed the data:

```bash
python -m cms_platform.ingest.check_updates --catalog-only
```

```sql
SELECT DATASET_ID, MAX(CMS_MODIFIED) AS LAST_LOADED_MODIFIED, MAX(LOADED_AT) AS LAST_LOAD
FROM RAW.CMS_LOAD_STATE GROUP BY DATASET_ID;
```

- **CMS date = last loaded date:** CMS really hasn't published. Nothing to do.
- **CMS date is newer but nothing loaded:** the DAG is paused, or recent runs failed. Unpause it
  and check the latest runs.

---

## 6. CMS added or renamed an ER measure

### Detect

- `dbt_build` fails `accepted_values` on `stg_ed__throughput.measure_id`, or
- `fact_ed_measure` has fewer rows than `stg_ed__throughput` (a measure missing from `dim_measure`).

```sql
SELECT MEASURE_ID, COUNT(*) FROM RAW.CMS_ED_MEASURES GROUP BY 1 ORDER BY 1;
```

### Fix

1. Add a row to `dbt/seeds/measure_reference.csv`: `measure_id`, plain-English `measure_name`,
   `short_name`, `patient_group`, `unit` (`minutes`, `percent` or `category`), `lower_is_better`.
2. Add the ID to the `accepted_values` test in `dbt/models/staging/_staging.yml`.
3. If it has a numeric score, add it to `NUMERIC_MEASURES` in
   `src/cms_platform/ingest/standardize_ed.py`.
4. To compare it with similar hospitals, add it to the list in
   `dbt/models/marts/mart_er_time_vs_peers.sql` (and a column in `int_hospital_ed_summary.sql`).
5. **Renamed measure** (for example `OP_18b` → `OP_18_b`): do the steps above for the new ID and
   remove the old one.
6. Run `pytest`, then trigger the DAG with `force_reload = true`.

---

## 7. Re-running the DAG safely

Every step can be run again without creating duplicates:

| Step | Why a re-run is safe |
|---|---|
| download, standardize, validate | Overwrite the files in `data/` |
| `upload_to_s3` | Same day → same S3 key, overwritten. Another day → a new date folder |
| `load_raw` | `TRUNCATE` then `COPY INTO` from **this run's** date folder only. Truncating also clears Snowflake's load history for the table, so the same file loads again instead of being skipped |
| `dbt_build` | Rebuilds every view and table from RAW |
| `record_load_state` | Runs last. Adds one row per dataset (a history, not a counter) |

To re-run part of a run: in the Airflow UI open the run → click the failed task → **Clear** with
*Downstream* ticked. To re-run everything: **Trigger DAG** (add `force_reload = true` if CMS hasn't
changed, see §8).

Never run two loads at the same time: `max_active_runs=1` in the DAG prevents it.

---

## 8. Forcing a reload and reading `RAW.CMS_LOAD_STATE`

### When CMS hasn't changed the data

A normal run stops after `check_for_updates` (the other tasks show as **skipped**). To run the whole
pipeline anyway, for example after changing a dbt model or a loader config:

- Airflow UI: **Trigger DAG w/ config** → `force_reload` = `true` → **Trigger**.
- Command line:

  ```bash
  docker exec cms-airflow airflow dags trigger cms_hospital_pipeline --conf '{"force_reload": true}'
  ```

If only dbt changed, running dbt is enough (no reload needed):

```bash
docker exec -it cms-airflow bash -c "cd /opt/airflow/project/dbt && \$DBT_BIN build"
```

### Reading the load state

```sql
-- every successful load, newest first
SELECT DATASET_ID, DATASET_NAME, CMS_MODIFIED, LOADED_AT, DAG_RUN_ID
FROM RAW.CMS_LOAD_STATE
ORDER BY LOADED_AT DESC;
```

- One row per dataset per **successful** run (including `force_reload` runs).
- A run that skipped or failed adds **no** rows.
- `check_for_updates` compares the catalog's `modified` date with `MAX(CMS_MODIFIED)` per dataset.

To make the next normal run reload (instead of using `force_reload`), delete the latest rows. This
is rarely needed, and the table is the pipeline's history, so prefer `force_reload`:

```sql
DELETE FROM RAW.CMS_LOAD_STATE
WHERE DAG_RUN_ID = (SELECT DAG_RUN_ID FROM RAW.CMS_LOAD_STATE ORDER BY LOADED_AT DESC LIMIT 1);
```
