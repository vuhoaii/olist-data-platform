# Olist Data Platform

[![CI](https://github.com/vuhoaii/olist-data-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vuhoaii/olist-data-platform/actions/workflows/ci.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-17695e)](LICENSE.txt)

This project analyzes **99,441 e-commerce orders in Brazil** to answer two questions. When were customers most likely to receive a late delivery? How well could we identify those orders at checkout?

The local pipeline uses Apache Airflow to orchestrate PostgreSQL transformations and Streamlit to display results. A second pipeline processes the same source files on Databricks using PySpark and Delta Lake. Both pipelines train XGBoost models and track experiments in MLflow.

[Key findings](#key-findings) · [Architecture](#architecture) · [Run the demo](#run-the-demo) · [SQL analysis](#sql-analysis) · [Late delivery prediction](#late-delivery-prediction) · [Testing](#testing)

## Key findings

| Total orders | Orders with known outcomes | Late deliveries | Late delivery rate | Mean delivery time |
|---:|---:|---:|---:|---:|
| 99,441 | 96,470 | 6,534 | **6.77%** | 12.56 days |

- **March 2018 had the highest late delivery rate** among months with at least 100 eligible orders. Of the 7,003 eligible orders placed that month, 1,328 arrived late (**18.96%**).
- **The definition of “late” matters.** Comparing exact timestamps would incorrectly flag 1,292 orders that arrived on the promised calendar date. The pipeline compares calendar dates.
- **The model identified 331 of 674 late deliveries** in the reference test set. It also raised 3,156 false alarms. That trade-off limits its usefulness for operational alerts.

See the [source data audit](docs/SOURCE_AUDIT.json) and [verification report](docs/VERIFICATION.md) for the underlying counts and evaluation conditions.

## Architecture

```mermaid
flowchart TD
    source["9 Olist CSV files"]
    source --> local["PostgreSQL · Bronze → Silver → Gold"]
    source --> cloud["Databricks · Bronze → Silver → Gold"]
    local --> localml["XGBoost and MLflow"]
    local --> dashboard["Streamlit dashboard"]
    localml --> dashboard
    local --> check["Compare row counts and hashes"]
    cloud --> check
    cloud --> cloudml["XGBoost and MLflow on Databricks"]
```

| Stage | Local environment | Databricks |
|---|---|---|
| Orchestration | Apache Airflow runs daily when the DAG is enabled | Lakeflow Jobs uses serverless compute. The schedule is paused by default. |
| Bronze | [Reload all nine CSV files](src/pipelines/load_bronze.py) into PostgreSQL | Use Auto Loader for the initial orders table and batch reads for the other eight sources |
| Silver | [SQL transformations](sql/silver/) standardize data types and remove duplicates | PySpark cleans the data, builds a calendar and assigns delivery labels |
| Gold | [Three tables](sql/gold/) serve the Streamlit dashboard | Seven Delta tables in `gold_olist_v2` support analytics |
| Model evaluation | MLflow tracks experiments and PostgreSQL stores evaluation reports | MLflow tracks experiments and a Delta table stores predictions by run ID |

### Local pipeline

The [refresh task](src/pipelines/run_pipeline.py) loads Bronze, builds Silver and Gold, and runs [16 data quality checks](src/pipelines/validate_gold.py) in a single PostgreSQL transaction. If any check exceeds its tolerance, PostgreSQL rolls back the entire refresh.

A successful refresh clears the previous model report and predictions from the dashboard so users see results for the current data only. If model evaluation fails, the refreshed Gold tables remain available. You can rerun the ML task independently.

### Databricks pipeline

Notebook **00** prepares the Unity Catalog volume. The job runs **01 Bronze → 02 Silver → 04 Gold → 03 MLflow**. Gold runs before model training because the model reads the Gold tables.

Run notebook **05** separately to compare row counts and hashes of selected fields across seven data groups against a [PostgreSQL export](databricks/checks/05_Olist_Postgres.sql). The two environments store their results independently. Streamlit reads from PostgreSQL.

[Databricks setup guide](databricks/README.md) · [Job configuration](databricks.yml) · [Detailed architecture diagram in Vietnamese](docs/architecture.png)

## Run the demo

The local demo requires Git, Docker Desktop and PowerShell. You can run it without a Databricks account. If you already have a local copy, open the project directory and skip the first two commands.

### 1. Prepare the data

```powershell
git clone https://github.com/vuhoaii/olist-data-platform.git
Set-Location .\olist-data-platform
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Replace the sample passwords and secret key in `.env`. Download the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) and extract all nine CSV files directly into `data/raw/`. Keep the [original filenames](src/pipelines/load_bronze.py).

<details>
<summary>Required files in data/raw</summary>

```text
olist_customers_dataset.csv
olist_geolocation_dataset.csv
olist_order_items_dataset.csv
olist_order_payments_dataset.csv
olist_order_reviews_dataset.csv
olist_orders_dataset.csv
olist_products_dataset.csv
olist_sellers_dataset.csv
product_category_name_translation.csv
```

</details>

### 2. Start the services

> **Reusing Docker volumes after moving the project?** Run `docker compose ls` to check the original project name. If it was `olist-order-main`, add `-p olist-order-main` immediately after `docker compose` in both startup commands. Keep the credentials for your existing database.

Run these commands from the project root. The first command creates the Docker network that both groups of services share.

```powershell
docker compose up -d --build
docker compose -f docker-compose.airflow.yml up -d
docker ps -a
```

### 3. Run the pipeline and explore the dashboard

1. Open [Airflow](http://localhost:8081). Sign in as `admin` with the password set in `AIRFLOW_ADMIN_PASSWORD`. Installing dependencies can take several minutes on the first startup.
2. Enable the [`olist_medallion_pipeline` DAG](orchestration/dags/olist_pipeline.py). If no run is queued or active, select **Trigger DAG** once. Wait for both tasks to show **Success**.
3. Open [Streamlit](http://localhost:8501). Click **Làm mới** (Refresh) and select **Tất cả** (All years) to see the full dataset. Select **2018** and inspect the March peak in the monthly late delivery chart.
4. To run the SQL query below, open [Adminer](http://localhost:8080). Choose PostgreSQL, enter `postgres` as the server and use your database credentials from `.env`. Applications outside Docker can connect to `127.0.0.1:5433`.

The [dashboard](app.py) shows monthly trends, the ten states with the highest late delivery rates, the distribution of delivery times and the most overdue orders. The charts require at least 100 eligible orders per month and 200 per state. The year filter applies to individual predictions. Model metrics always cover the full historical test set.

## SQL analysis

The [orders fact table](sql/gold/fact_orders.sql) contains one row per `order_id`. The pipeline aggregates line items before joining them to orders to avoid double counting. Merchandise and freight for delivered orders totaled **BRL 15,419,773.75** before adjustments for returns.

An order is eligible for evaluation when its status is `delivered` and both the actual and estimated delivery dates are available. Otherwise, `is_late` is `NULL`. Using `COUNT(f.is_late)` keeps these unknown outcomes out of the denominator.

### Which purchase months had the highest late delivery rates?

```sql
SELECT
    TO_CHAR(d.full_date, 'YYYY-MM') AS purchase_month,
    COUNT(f.is_late) AS eligible_orders,
    COUNT(*) FILTER (WHERE f.is_late) AS late_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE f.is_late)
          / NULLIF(COUNT(f.is_late), 0), 2) AS late_pct
FROM gold.fact_orders AS f
JOIN gold.dim_date AS d ON d.date_key = f.order_date_key
GROUP BY 1
HAVING COUNT(f.is_late) >= 100
ORDER BY late_pct DESC, purchase_month
LIMIT 3;
```

| Purchase month | Eligible orders | Late orders | Late delivery rate |
|---|---:|---:|---:|
| 2018-03 | 7,003 | 1,328 | 18.96% |
| 2018-02 | 6,555 | 926 | 14.13% |
| 2017-11 | 7,288 | 904 | 12.40% |

## Late delivery prediction

The model estimates delivery risk from the promised lead time, basket value, seller-to-customer distance, order volume over the previous seven days and historical delivery promises on the same route. The pipeline uses actual delivery dates to establish outcomes and determine when labels became available.

### Training and evaluation

The [feature pipeline](src/ml/features.py) builds four sets of 4, 16, 24 and 28 features. The [evaluation code](src/ml/evaluate.py) tests three XGBoost configurations per set, for a total of 12 candidates.

Orders are sorted by purchase time and split at the 40th, 60th and 80th percentiles. For each of the first three periods, the pipeline excludes orders placed in the final 45 days and any orders still undelivered at the cutoff. This prevents the model from using outcomes that would have been unknown at the time. The final test period retains all eligible orders.

| Stage | Orders after filtering | Purpose |
|---|---:|---|
| Training | 29,041 | Fit the XGBoost classifiers |
| Calibration | 8,790 | Calibrate probabilities with logistic regression |
| Validation | 8,803 | Select the model by average precision and the decision threshold by weighted F1 |
| Testing | 19,294 | Evaluate the selected model and threshold on the latest period |

### Results for `xgb_28`

The baseline assigns every order the late delivery rate observed in the training set. The following results come from the [reference run](docs/VERIFICATION.md) with XGBoost 3.1.3.

| Metric | Baseline | xgb_28 | Better direction |
|---|---:|---:|---|
| Validation average precision | 0.1476 | 0.2468 | Higher |
| Validation Brier score | 0.1382 | 0.1265 | Lower |
| Test average precision | 0.0349 | 0.0838 | Higher |
| Test Brier score | 0.0337 | 0.0352 | Lower |

**Why is the model still experimental?** It beat the baseline on both validation metrics. On the test set, it ranked risky orders more effectively, but its probability estimates had a worse Brier score. At the selected threshold, it detected **49.11% of late deliveries** and only **9.49% of alerts** were correct. Before using these alerts operationally, evaluate the model on a new period and compare the cost of false alarms with the cost of missed delays.

The [publishing code](src/ml/run.py) stores evaluation history in `ml.evaluation_runs` and the current report in `ml.current_evaluation`. It writes individual predictions to `ml.historical_predictions` only when the model beats the baseline on both validation metrics. Use `model_run_id` to match the dashboard results to the corresponding MLflow run.

## Testing

[GitHub Actions](.github/workflows/ci.yml) runs Ruff and pytest with PostgreSQL 15 on pull requests and pushes to `main`. The [reference verification run](docs/VERIFICATION.md) passed **50 tests**, including 16 SQL integration tests. Databricks deployment is disabled by default.

To run the checks locally, use Python 3.12 from the project root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -q
```

> **Use a dedicated test database.** Pytest skips the SQL integration tests when `TEST_DATABASE_URL` is unset. To run the full suite, point it to a separate database whose name ends in `_test`. The tests drop and recreate the Bronze, Silver and Gold schemas in that database.

<details>
<summary>Run the pipeline or retrain the model directly in Python</summary>

Use the virtual environment created above. Start PostgreSQL, configure `.env` and wait for any active Airflow run to finish. The first command refreshes all data. If Gold is already up to date and you only need to evaluate the model, run the second command on its own.

```powershell
.\.venv\Scripts\python.exe -m src.pipelines.run_pipeline
.\.venv\Scripts\python.exe -m src.ml.run
```

MLflow stores runs in `artifacts/mlruns_windows` on Windows and `artifacts/mlruns_linux` when running under Airflow on Linux.

</details>

## License and data

The source code is available under the [MIT License](LICENSE.txt). The Olist dataset is subject to the [terms on Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce). Keep `.env`, raw data, logs and trained models out of Git.
