"""Evaluate from Bronze and publish directly to PostgreSQL, not through CSV."""

import argparse
import json
import os
import uuid
import platform
import numpy as np
import sklearn
import xgboost
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd
import joblib
from src.ml.features import COLS, build_features
from src.ml.evaluate import evaluate
from src.pipelines.load_bronze import FILES_TO_LOAD
from src.utils.db_utils import PROJECT_ROOT, get_db_engine


def runtime_versions():
    # Use imported packages so both xgboost and xgboost-cpu are supported.
    return {
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "scikit-learn": sklearn.__version__,
        "xgboost": xgboost.__version__,
        "joblib": joblib.__version__,
    }


def save(report, c, out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    joblib.dump({k: c[k] for k in ["model", "calibrator", "columns", "threshold"]}, out / "model.joblib")


def log_mlflow(report, c):
    import mlflow

    # Existing MLflow experiments retain absolute artifact paths. Keep local
    # file stores separate so Linux never reuses a Windows drive URI.
    store_name = "mlruns_windows" if os.name == "nt" else "mlruns_linux"
    store = (PROJECT_ROOT / "artifacts" / store_name).resolve()
    store.parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(store.as_uri())
    mlflow.set_experiment("olist-historical-delivery")
    with mlflow.start_run(run_name=report["selected"]) as run:
        report["model_run_id"] = run.info.run_id
        report["versions"] = {**runtime_versions(), "mlflow": mlflow.__version__}
        mlflow.log_params({"version_" + k: v for k, v in report["versions"].items()})
        mlflow.set_tag("validation_research_gate", str(report["validation_research_gate"]).lower())
        print(f"MLflow artifact URI = {run.info.artifact_uri}", flush=True)
        mlflow.log_param("threshold", c["threshold"])
        mlflow.log_param("features", len(c["columns"]))
        mlflow.set_tag("operational_approved", "false")
        mlflow.log_dict(report, "metrics.json")
        for key, value in report["models"][report["selected"]]["test"].items():
            if isinstance(value, (int, float)):
                mlflow.log_metric("test_" + key, value)
        with TemporaryDirectory() as tmp:
            save(report, c, Path(tmp))
            mlflow.log_artifact(str(Path(tmp) / "model.joblib"))
        return run.info.run_id


def publish(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(20261205)")
        sources = {
            k: pd.read_sql_query(f"SELECT {', '.join(cols)} FROM bronze.{k}", conn)
            for k, cols in COLS.items()
        }
        features = build_features(sources)
        gold = pd.read_sql_query(
            "SELECT order_id, is_late FROM gold.fact_orders WHERE is_late IS NOT NULL", conn
        )
        check = features[["order_id", "is_late"]].merge(
            gold,
            on="order_id",
            how="outer",
            suffixes=("_feature", "_gold"),
            indicator=True,
            validate="one_to_one",
        )
        if not (check["_merge"].eq("both") & check.is_late_feature.eq(check.is_late_gold)).all():
            raise ValueError("Feature labels or eligible cohort disagree with Gold; run atomic refresh first")
        report, c, test = evaluate(features)
        run_id = log_mlflow(report, c)
        report["model_run_id"] = run_id
        print(json.dumps(report, indent=2))
        conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS ml")
        conn.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS ml.evaluation_runs (model_run_id TEXT PRIMARY KEY, report JSONB NOT NULL)"
        )
        conn.exec_driver_sql(
            "INSERT INTO ml.evaluation_runs VALUES (%s, CAST(%s AS jsonb))", (run_id, json.dumps(report))
        )
        conn.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS ml.current_evaluation (model_run_id TEXT PRIMARY KEY, report JSONB NOT NULL)"
        )
        conn.exec_driver_sql("TRUNCATE ml.current_evaluation")
        conn.exec_driver_sql(
            "INSERT INTO ml.current_evaluation VALUES (%s, CAST(%s AS jsonb))", (run_id, json.dumps(report))
        )
        if not report["validation_research_gate"]:
            conn.exec_driver_sql("DROP TABLE IF EXISTS ml.historical_predictions")
            return report
        p, t = c["test_prob"], c["threshold"]
        df = pd.DataFrame(
            {
                "order_id": test.order_id.to_numpy(),
                "late_probability": p,
                "threshold": t,
                "predicted_late": (p >= t).astype(int),
                "actual_late": test.is_late.to_numpy(),
                "model_run_id": run_id,
            }
        )
        df.to_sql("historical_predictions", conn, schema="ml", if_exists="replace", index=False)
        bad = conn.exec_driver_sql(
            "SELECT COUNT(*) FROM ml.historical_predictions p LEFT JOIN gold.fact_orders f USING(order_id) WHERE f.order_id IS NULL OR f.is_late IS DISTINCT FROM (p.actual_late=1)"
        ).scalar()
        if bad:
            raise ValueError(f"{bad} labels disagree with Gold; rollback")
        conn.exec_driver_sql("ALTER TABLE ml.historical_predictions ADD PRIMARY KEY(order_id)")
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "artifacts" / "ml")
    args = parser.parse_args()
    if args.offline:
        sources = {
            k: pd.read_csv(PROJECT_ROOT / "data" / "raw" / FILES_TO_LOAD[k], usecols=cols, dtype=str)
            for k, cols in COLS.items()
        }
        report, c, _ = evaluate(build_features(sources))
        report["offline_run_id"] = str(uuid.uuid4())
        import hashlib

        report["source_sha256"] = {
            k: hashlib.sha256((PROJECT_ROOT / "data" / "raw" / FILES_TO_LOAD[k]).read_bytes()).hexdigest()
            for k in COLS
        }
        report["versions"] = runtime_versions()
        save(report, c, args.output)
        print(json.dumps(report, indent=2))
    else:
        engine = get_db_engine()
        try:
            publish(engine)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
