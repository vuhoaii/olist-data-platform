"""Atomic PostgreSQL refresh; run this entry point instead of separate stages."""
import json
import uuid
from sqlalchemy import text
from src.pipelines.load_bronze import source_paths, load_connection
from src.pipelines.run_silver import SILVER_SQL
from src.pipelines.run_gold import GOLD_SQL
from src.pipelines.validate_gold import check_connection
from src.utils.db_utils import PROJECT_ROOT, get_db_engine, execute_sql_files


def refresh(engine, raw_dir):
    paths = source_paths(raw_dir)
    run_id = str(uuid.uuid4())
    with engine.begin() as conn:
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(20261205)")
        counts = load_connection(conn, paths)
        execute_sql_files(conn, SILVER_SQL)
        execute_sql_files(conn, GOLD_SQL)
        failures, warnings = check_connection(conn)
        if failures:
            raise RuntimeError(f"DQ failed; all stages rolled back: {failures}")
        conn.exec_driver_sql("DROP TABLE IF EXISTS ml.historical_predictions")
        conn.exec_driver_sql("DROP TABLE IF EXISTS ml.current_evaluation")
        conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS audit")
        conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS audit.pipeline_runs (
            run_id TEXT PRIMARY KEY, committed_at TIMESTAMPTZ DEFAULT clock_timestamp(),
            source_counts JSONB NOT NULL, warnings JSONB NOT NULL)""")
        conn.execute(text("""INSERT INTO audit.pipeline_runs(run_id, source_counts, warnings)
            VALUES (:id, CAST(:counts AS jsonb), CAST(:warnings AS jsonb))"""),
            {"id": run_id, "counts": json.dumps(counts), "warnings": json.dumps(warnings)})
    print(f"Committed pipeline run {run_id}")
    return run_id


def main():
    engine = get_db_engine()
    try:
        refresh(engine, PROJECT_ROOT / "data/raw")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
