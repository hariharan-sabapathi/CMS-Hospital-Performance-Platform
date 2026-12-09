# Setup Guide (simple English)

This guide takes you from zero to a working pipeline:

```
data.cms.gov → Python (download, standardize, validate) → AWS S3 → Snowflake (COPY INTO) → dbt → Power BI
               ↑ Airflow runs all of this once a month, and only when CMS published new data
```

Do the steps **in order**. AWS and Snowflake need each other in step 4, so
you will go back and forth once. That is normal.

Placeholders you will replace everywhere:

| Placeholder | Example | Where you get it |
|---|---|---|
| `<BUCKET_NAME>` | `yourname-cms-hospital-raw` | You choose it in step 2.1 |
| `<AWS_ACCOUNT_ID>` | `123456789012` | AWS console, top-right menu |
| `<SNOWFLAKE_READ_ROLE_NAME>` | `snowflake-cms-s3-read-role` | You choose it in step 4.2 |
| `<PUBLIC_KEY>` | `MIIBIjANBgkq...` (one long line) | Step 3.2 |
| `<STORAGE_AWS_IAM_USER_ARN>`, `<EXTERNAL_ID>` | `arn:aws:iam::...:user/...`, `AB12345_SFCRole=...` | Step 4.3 |

> Fill these in **only in the copy you paste into AWS or Snowflake**, not in
> the files in this folder. The committed files keep the placeholders, so no
> account details ever end up on GitHub.

---

## 0. What you need first

1. **Docker Desktop** (running). Give it at least 4 GB memory (Settings → Resources).
2. **Python 3.11 or newer** on your computer.
3. **VS Code** (optional, but the commands below are written for its terminal: **Terminal → New Terminal**).
4. An **AWS account** (free tier is fine; this project costs cents).
5. A **Snowflake account**. A free trial works: https://signup.snowflake.com
   - Choose **Standard** or **Enterprise**, cloud **AWS**, and a **region**
     (for example `US East (N. Virginia)` = `us-east-1`).
   - **Remember the region.** Create your S3 bucket in the **same region**
     (faster, and no data transfer fees).
6. **Power BI Desktop** (Windows) for the dashboard in step 9.

Open the project folder in VS Code, open a terminal, and copy the settings file:

```bash
cp .env.example .env
```

(Windows PowerShell: `copy .env.example .env`)

You will fill in `.env` as you go. **Never commit `.env` or the `keys/` folder.** Both are in `.gitignore`.

---

## 1. Install the Python packages

Create a virtual environment and install the project with its dev tools
(pytest, ruff, dbt):

```bash
python -m venv .venv
```

macOS / Linux:
```bash
source .venv/bin/activate
```

Windows PowerShell:
```powershell
.venv\Scripts\Activate.ps1
```

Then:
```bash
pip install -e ".[dev]"
```

In VS Code, pick this environment once: **Ctrl+Shift+P → Python: Select
Interpreter → `.venv`**. New terminals then activate it by themselves.

Check that everything works (no cloud account needed yet):

```bash
pytest
ruff check .
```

### 1.1 Try the first steps on your computer (optional, no cloud needed)

These are the same steps Airflow runs at the start. They show you the real
data and counts before you set up AWS or Snowflake.

```bash
python -m cms_platform.ingest.check_updates --catalog-only   # CMS catalog dates
python -m cms_platform.ingest.download                       # downloads 2 files (~40 MB) to data/raw/
python -m cms_platform.ingest.standardize_ed                 # prints rows read / kept / hospitals
python -m cms_platform.ingest.loader                         # validates, writes data/bronze/*.csv
```

You should see `Emergency Department rows kept: 32585` (or a similar number
for a newer CMS release) and `[PASS]` for every check.

---

## 2. AWS – part 1: bucket and the "writer" user

### 2.1 Create the S3 bucket

1. AWS console → search **S3** → **Create bucket**.
2. **Bucket name**: something unique, e.g. `yourname-cms-hospital-raw`. This is `<BUCKET_NAME>`.
3. **Region**: the same region as your Snowflake account.
4. Leave **Block all public access** turned **ON**.
5. Click **Create bucket**.

You don't need to create folders. Airflow creates `raw/cms_hospital_info/...` and `raw/cms_ed_measures/...` by itself.

### 2.2 Create the policy for Airflow's uploads (write-only)

Airflow only needs to **put files** in `raw/`. Nothing else.

1. AWS console → **IAM** → **Policies** → **Create policy** → tab **JSON**.
2. Paste the content of `aws/s3-writer-policy.json` and replace `<BUCKET_NAME>` (2 places).
3. Next → name it **`cms-s3-writer-policy`** → **Create policy**.

### 2.3 Create the IAM user for Airflow

1. IAM → **Users** → **Create user**.
2. User name: **`cms-s3-writer`**. Do **not** give console access.
3. **Attach policies directly** → tick **`cms-s3-writer-policy`** → Create user.
4. Open the user → tab **Security credentials** → **Create access key**.
5. Use case: **Application running outside AWS** → Next → Create.
6. Copy both values into `.env`:

```
AWS_REGION=us-east-1                    # your bucket's region
S3_BUCKET=yourname-cms-hospital-raw     # your bucket name
AWS_ACCESS_KEY_ID=your-aws-access-key-id
AWS_SECRET_ACCESS_KEY=your-aws-secret-access-key
```

> The secret is shown only once. If you lose it, delete the key and make a new one.

---

## 3. Snowflake – part 1: warehouse, database, role, user

### 3.1 Find your account identifier

In Snowflake (Snowsight): click your name at the **bottom-left** → **Account** →
**View account details**. Copy **Account identifier**. It looks like
`ORGNAME-ACCOUNTNAME`. Put it in `.env` (lower case is fine, use a dash, not a dot):

```
SNOWFLAKE_ACCOUNT=orgname-accountname
```

### 3.2 Create a key pair for the service user

Airflow and dbt log in to Snowflake as a **service user** with a **key pair**
instead of a password. (Snowflake is phasing out password-only logins, and keys are safer anyway.)

```bash
python scripts/generate_snowflake_keypair.py
```

This creates `keys/rsa_key.p8` (private, stays on your computer) and prints a
long one-line **public key**. Copy that line.

### 3.3 Run the setup script

1. Snowsight → **Projects → Worksheets** → **+** → **SQL Worksheet**.
2. Open `snowflake/01_setup_account.sql`, paste it into the worksheet.
3. Replace `<PUBLIC_KEY>` with the public key from 3.2.
4. Optional: change `CREDIT_QUOTA = 10` (step 14) to your monthly budget in credits.
5. Click the dropdown next to **Run** → **Run All**.

This creates:

| Object | Name | What for |
|---|---|---|
| Warehouse | `CMS_WH` (X-Small, auto-suspends after 60 s) | The compute that runs queries |
| Database | `CMS_DB` | Holds everything |
| Schema | `CMS_DB.RAW` | Files loaded from S3, plus the load-state table |
| Role | `CMS_ROLE` | Permissions for Airflow + dbt |
| User | `CMS_SVC` (service user, key login) | The login Airflow + dbt use |
| Resource monitor | `CMS_MONITOR` | Notifies at 80% and suspends the warehouse at 100% of the monthly quota |

The `.env` defaults already match these names:

```
SNOWFLAKE_USER=CMS_SVC
SNOWFLAKE_ROLE=CMS_ROLE
SNOWFLAKE_WAREHOUSE=CMS_WH
SNOWFLAKE_DATABASE=CMS_DB
```

dbt creates the `STAGING`, `INTERMEDIATE`, `MARTS` and `SEEDS` schemas by itself on its first run.

---

## 4. Connect Snowflake to S3 (AWS ↔ Snowflake handshake)

Snowflake reads your bucket by **assuming an IAM role** in your AWS account.
This needs a few small steps that go back and forth.

### 4.1 AWS: create the read policy

1. IAM → **Policies** → **Create policy** → **JSON**.
2. Paste `aws/snowflake-read-policy.json`, replace `<BUCKET_NAME>` (3 places).
3. Name: **`snowflake-cms-s3-read-policy`** → Create.

### 4.2 AWS: create the role (with a temporary trust)

1. IAM → **Roles** → **Create role**.
2. Trusted entity type: **AWS account** → **This account**.
3. Tick **Require external ID** and type `0000` (temporary, we replace it in 4.4).
4. Next → attach **`snowflake-cms-s3-read-policy`** → Next.
5. Role name: **`snowflake-cms-s3-read-role`** (this is `<SNOWFLAKE_READ_ROLE_NAME>`) → Create role.
6. Open the role and copy its **ARN**, e.g. `arn:aws:iam::123456789012:role/snowflake-cms-s3-read-role`.

### 4.3 Snowflake: create the storage integration

1. Open `snowflake/02_storage_integration.sql` in a worksheet.
2. Replace `<AWS_ACCOUNT_ID>`, `<SNOWFLAKE_READ_ROLE_NAME>` and `<BUCKET_NAME>`.
3. Run All.
4. In the result of `DESC INTEGRATION CMS_S3_INT`, copy two values:
   - `STORAGE_AWS_IAM_USER_ARN` (looks like `arn:aws:iam::999999999999:user/abc1-s-xyz`)
   - `STORAGE_AWS_EXTERNAL_ID` (looks like `AB12345_SFCRole=2_abcdef...=`)

### 4.4 AWS: fix the role's trust policy

1. IAM → Roles → **`snowflake-cms-s3-read-role`** → tab **Trust relationships** → **Edit trust policy**.
2. Replace everything with `aws/snowflake-trust-policy.json`, and fill in
   `<STORAGE_AWS_IAM_USER_ARN>` and `<EXTERNAL_ID>` with the two values from 4.3.
3. **Update policy**.

Now Snowflake (and only your Snowflake account) can read `s3://<BUCKET_NAME>/raw/`.

### 4.5 Snowflake: file format, stage and RAW tables

1. Open `snowflake/03_stage_and_raw_tables.sql`, replace `<BUCKET_NAME>`, Run All.
2. It creates the file format `RAW.CMS_CSV`, the stage `RAW.CMS_STAGE`, and three tables:
   `CMS_HOSPITAL_INFO`, `CMS_ED_MEASURES` and `CMS_LOAD_STATE`.
3. The last line, `LIST @RAW.CMS_STAGE;`, returns **no rows** for now (the bucket is empty) and
   **no error**. If you get an *access denied* error, re-check step 4.4.

### 4.6 (Optional) Test one load by hand

If you ran step 1.1, you already have the two validated files in `data/bronze/`.

1. S3 console → your bucket → **Create folder** `raw` → inside it upload
   `data/bronze/cms_hospital_info.csv` to `raw/cms_hospital_info/date=2026-01-01/`
   and `data/bronze/cms_ed_measures.csv` to `raw/cms_ed_measures/date=2026-01-01/`.
2. In Snowflake, `LIST @CMS_DB.RAW.CMS_STAGE;` now shows both files.
3. Run the `COPY INTO` statements from `run_commands.txt` (section "manual load"),
   then `dbt build` from step 8.2. Airflow does all of this for you in step 7.

---

## 5. Fill in `.env`

By now `.env` should have:

| Variable | Value |
|---|---|
| `AWS_REGION`, `S3_BUCKET` | Your bucket's region and name (2.1) |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | The `cms-s3-writer` access key (2.3) |
| `SNOWFLAKE_ACCOUNT` | Your account identifier (3.1) |
| `SNOWFLAKE_USER`, `_ROLE`, `_WAREHOUSE`, `_DATABASE` | Keep the defaults `CMS_SVC`, `CMS_ROLE`, `CMS_WH`, `CMS_DB` |
| `SNOWFLAKE_PRIVATE_KEY_PATH` | Keep `./keys/rsa_key.p8` (used outside Docker) |
| `AIRFLOW_ADMIN_PASSWORD` | Any strong password for the Airflow web page |
| `AIRFLOW_UID` | **Linux only:** the output of `id -u`. Windows/macOS: leave `50000` |

Test the Snowflake login from your computer:

macOS / Linux:
```bash
set -a; source .env; set +a
python -m cms_platform.ingest.check_updates
```

Windows PowerShell:
```powershell
Get-Content .env | Where-Object { $_ -match '^\s*[^#].*=' } | ForEach-Object { $k,$v = $_ -split '=',2; Set-Item "env:$($k.Trim())" ($v -replace '\s+#.*$','').Trim() }
python -m cms_platform.ingest.check_updates
```

It prints both CMS dates, `last loaded never`, and `New CMS data: yes, reloading`.
That means the catalog, your key and `RAW.CMS_LOAD_STATE` all work.

---

## 6. Start Airflow (Docker)

```bash
docker compose up -d --build
```

The first time takes a few minutes (it builds the Airflow image with dbt inside).
Check it is running:

```bash
docker ps
```

You should see `cms-airflow`. Follow its start-up with `docker logs -f cms-airflow`
(Ctrl+C to stop following).

> The Airflow → Snowflake and Airflow → AWS connections are created
> automatically from your `.env` (`AIRFLOW_CONN_SNOWFLAKE_DEFAULT` and
> `AIRFLOW_CONN_AWS_DEFAULT` in `docker-compose.yaml`), so you don't need to
> add them in the Airflow UI.

---

## 7. Run the DAG

1. Open http://localhost:8080 → log in with **admin** and your `AIRFLOW_ADMIN_PASSWORD`.
2. Find the DAG **`cms_hospital_pipeline`**. New DAGs start **paused**:
   click the toggle to **unpause** it.
3. Click ▶ **Trigger DAG** to run it now (after that it runs once a month by itself).

What the DAG does:

| Task | What happens |
|---|---|
| `check_for_updates` | Reads the CMS catalog and `RAW.CMS_LOAD_STATE`. If CMS hasn't changed either dataset, all later tasks are **skipped** (pink), not failed. |
| `download_cms_files` | Downloads both CSV files from the catalog's download links |
| `standardize_ed` | Keeps the Emergency Department rows and cleans them |
| `validate_and_land` | The config-driven loader. Fails the run if any check fails |
| `upload_to_s3` | Uploads both files to `raw/<table>/date=<today>/` |
| `load_raw` | `TRUNCATE` + `COPY INTO` the two RAW tables |
| `dbt_build` | `dbt deps`, `dbt source freshness`, `dbt build` (models + 73 tests) |
| `record_load_state` | One `CMS_LOAD_STATE` row per dataset |

All tasks should turn **green**. Click a task → **Logs** if one fails (see `RUNBOOK.md`).

**Check the "only when CMS changed" logic:** trigger the DAG a second time.
This time `check_for_updates` is green and every other task is **skipped**.

**Force a reload anyway:** **Trigger DAG w/ config** → set `force_reload` to
`true` → Trigger. All tasks run again and the row counts stay the same.

---

## 8. See the results

### 8.1 In Snowflake

Run `snowflake/04_validation_queries.sql` (or just these):

```sql
USE ROLE CMS_ROLE; USE WAREHOUSE CMS_WH; USE DATABASE CMS_DB;

SELECT * FROM RAW.CMS_LOAD_STATE ORDER BY LOADED_AT DESC;
SELECT * FROM MARTS.MART_ER_TIME_BY_STATE WHERE MEASURE_ID = 'OP_18b' ORDER BY MEDIAN_VALUE DESC;
SELECT * FROM MARTS.MART_ER_TIME_VS_PEERS WHERE MEASURE_ID = 'OP_18b' ORDER BY GAP_VS_PEERS DESC LIMIT 20;
```

> To browse with your own Snowflake login, run
> `GRANT ROLE CMS_ROLE TO USER <your_login>;` as ACCOUNTADMIN.

### 8.2 (Optional) Run dbt from your computer

Useful while changing models. Airflow is not needed for this. With `.venv`
active and `.env` loaded (step 5):

macOS / Linux:
```bash
export DBT_PROFILES_DIR=$PWD/dbt SNOWFLAKE_PRIVATE_KEY_PATH=$PWD/keys/rsa_key.p8
cd dbt && dbt debug && dbt deps && dbt build
```

Windows PowerShell:
```powershell
$env:DBT_PROFILES_DIR = "$PWD\dbt"; $env:SNOWFLAKE_PRIVATE_KEY_PATH = "$PWD\keys\rsa_key.p8"
cd dbt; dbt debug; dbt deps; dbt build
```

`dbt debug` should end with **All checks passed!**

---

## 9. Power BI

1. Power BI Desktop → **Get data** → **Snowflake**.
2. Server: `<SNOWFLAKE_ACCOUNT>.snowflakecomputing.com`, Warehouse: `CMS_WH`.
3. Sign in with **your own** Snowflake login (after the `GRANT ROLE` in 8.1),
   then pick these tables from `CMS_DB` → `MARTS`:
   `MART_ER_TIME_BY_STATE`, `MART_ER_TIME_BY_HOSPITAL_TYPE`,
   `MART_ER_TIME_VS_PEERS`, `DIM_HOSPITAL`, `DIM_MEASURE`.
   (If sign-in fails, export each table to CSV from Snowsight and load the CSVs.)
4. Build three pages:
   - **ER time by state:** filled map or bar chart of `MEDIAN_VALUE` by `STATE`,
     with a `MEASURE_ID` slicer (default `OP_18b`).
   - **By hospital type and volume:** filter `BREAKDOWN = 'hospital type + ER volume'`;
     bar chart of `MEDIAN_VALUE` by `HOSPITAL_TYPE` and `ED_VOLUME_GROUP`.
   - **Hospital vs similar hospitals:** a slicer on `HOSPITAL_NAME`; cards for
     `HOSPITAL_VALUE`, `PEER_MEDIAN`, `MINUTES_FASTER_IF_MATCHED_PEERS`, and the `PEER_GROUP`.
5. Save as `powerbi/healthcare.pbix` and put screenshots in `docs/screenshots/`.

---

## 10. Troubleshooting

| Problem | Likely cause | Fix |
|---|---|---|
| `download_cms_files` fails with a connection error or timeout | data.cms.gov is slow or down | Airflow retries twice. If it still fails, run the DAG again later (see `RUNBOOK.md` §1) |
| `validate_and_land` fails with `[FAIL] ... columns_present` | CMS renamed a column in a new release | `RUNBOOK.md` §2 |
| `upload_to_s3` fails with `AccessDenied` | Wrong keys, or the writer policy has the wrong bucket name | Re-check `.env` and step 2.2, then `docker compose up -d` |
| `LIST @RAW.CMS_STAGE` → *Access Denied* / *not authorized to perform sts:AssumeRole* | Trust policy (4.4) wrong | Re-copy both values from `DESC INTEGRATION CMS_S3_INT` exactly |
| `load_raw`: *Insufficient privileges* / *object does not exist* | Script 03 not run, or run with a different role | Run `03_stage_and_raw_tables.sql` again as written (it uses `CMS_ROLE`) |
| Any Snowflake login error: *JWT token is invalid* | Public key in Snowflake doesn't match `keys/rsa_key.p8` | `ALTER USER CMS_SVC SET RSA_PUBLIC_KEY='<new key>';` with the key printed by the script |
| *Account … not found* / can't connect | Wrong `SNOWFLAKE_ACCOUNT` format | Use `orgname-accountname` from step 3.1 (dash, no `.snowflakecomputing.com`) |
| `dbt_build` fails on a test | A data rule broke in a new CMS release | `RUNBOOK.md` §4 |
| Every task after `check_for_updates` is pink (skipped) | CMS hasn't published new data since the last load | Expected. Use `force_reload` (step 7) to run anyway |
| Changed `.env` but nothing changed | The container keeps old values | `docker compose up -d` (recreates the container) |
| Airflow UI doesn't open | Still starting (first start runs DB migrations) | Wait 1–2 minutes; `docker logs cms-airflow` |
| Permission denied writing `data/` or `airflow/logs` (Linux only) | Container user doesn't own the folders | Set `AIRFLOW_UID` in `.env` to `id -u`, then `docker compose up -d` |

---

## 11. Costs and cleanup

- **Snowflake**: the X-Small warehouse uses about 1 credit per hour **while running**.
  It auto-suspends after 60 seconds idle, and a full DAG run keeps it awake for a few minutes.
  A run that skips (CMS unchanged) only runs one tiny query. The resource monitor
  `CMS_MONITOR` suspends the warehouse if the monthly quota is used up.
- **Pause the DAG** (or `docker compose down`) when you're not demoing. The monthly
  schedule only matters while Airflow is running.
- **AWS**: storing a few MB in S3 costs fractions of a cent.

Stop Airflow:

```bash
docker compose down
```

To delete cloud resources: empty and delete the S3 bucket; delete the IAM user,
role and the three policies; in Snowflake run (as ACCOUNTADMIN)
`DROP DATABASE CMS_DB; DROP WAREHOUSE CMS_WH; DROP USER CMS_SVC; DROP ROLE CMS_ROLE; DROP INTEGRATION CMS_S3_INT; DROP RESOURCE MONITOR CMS_MONITOR;`.
