"""Import held-out historical predictions; reject stale/mismatched labels."""
import argparse
import pandas as pd
from src.utils.db_utils import get_db_engine

COLUMNS = ["order_id", "late_probability", "threshold", "predicted_late", "actual_late", "model_run_id"]


def read_predictions(path):
    frame = pd.read_csv(path, dtype={"order_id": str, "model_run_id": str})
    if set(frame.columns) != set(COLUMNS) or frame.empty or frame.isna().any().any():
        raise ValueError("Prediction CSV missing columns/values or empty")
    if frame.order_id.duplicated().any() or frame.model_run_id.nunique() != 1:
        raise ValueError("Expected unique orders and one model run")
    for key in ("late_probability", "threshold"):
        frame[key] = pd.to_numeric(frame[key], errors="raise")
        if not frame[key].between(0, 1).all():
            raise ValueError(f"Invalid {key}")
    if frame.threshold.nunique() != 1:
        raise ValueError("Expected one threshold")
    for key in ("predicted_late", "actual_late"):
        if not frame[key].isin([0, 1]).all():
            raise ValueError(f"Invalid {key}")
    if not (frame.predicted_late == (frame.late_probability >= frame.threshold).astype(int)).all():
        raise ValueError("Predictions disagree with threshold")
    return frame[COLUMNS]


def import_predictions(engine, path):
    frame = read_predictions(path)
    with engine.begin() as conn:
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(20261205)")
        conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS ml")
        conn.exec_driver_sql("DROP TABLE IF EXISTS ml.current_evaluation")
        frame.to_sql("historical_predictions", conn, schema="ml", if_exists="replace", index=False)
        mismatches = conn.exec_driver_sql("""SELECT COUNT(*) FROM ml.historical_predictions p
            LEFT JOIN gold.fact_orders f USING(order_id)
            WHERE f.order_id IS NULL OR f.is_late IS DISTINCT FROM (p.actual_late = 1)""").scalar()
        if mismatches:
            raise ValueError(f"{mismatches} historical labels do not match local Gold; rollback")
    return len(frame)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    args = parser.parse_args()
    engine = get_db_engine()
    try:
        print(f"Imported {import_predictions(engine, args.csv)} held-out historical predictions")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
