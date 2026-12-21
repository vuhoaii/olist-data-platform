from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

default_args = {
    "owner": "data_engineer",
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}

PROJECT_DIR = "/opt/airflow/project"

# Thông tin đăng nhập (POSTGRES_*) được truyền qua env_file của container.
# append_env=True: giữ nguyên PATH/biến môi trường của Airflow, chỉ ghi đè các biến dưới đây.
ENV_OVERRIDES = {
    "DB_HOST": "olist_postgres",  # tên container Postgres trong Docker network
    "DB_PORT": "5432",
    "PYTHONPATH": PROJECT_DIR,
}


def python_task(task_id: str, module: str) -> BashOperator:
    return BashOperator(
        task_id=task_id,
        bash_command=f"cd {PROJECT_DIR} && python -m {module}",
        env=ENV_OVERRIDES,
        append_env=True,
    )


with DAG(
    dag_id="olist_medallion_pipeline",
    default_args=default_args,
    description="Bronze -> Silver -> Gold -> Data Quality (full refresh)",
    schedule="@daily",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["olist", "medallion"],
) as dag:
    refresh = python_task("refresh_and_validate_atomically", "src.pipelines.run_pipeline")

    evaluate_ml = python_task("evaluate_historical_ml", "src.ml.run")
    refresh >> evaluate_ml
