"""Tầng Gold: dimension và fact (grain: một dòng một đơn hàng)."""
import sys

from src.utils.db_utils import get_db_engine, execute_sql_files
from src.pipelines.validate_gold import check_connection

GOLD_SQL = [
    "sql/gold/dim_date.sql",
    "sql/gold/dim_customer.sql",
    "sql/gold/fact_orders.sql",
]


def main() -> int:
    print("Bắt đầu tầng Gold ...")
    engine = get_db_engine()
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(20261205)")
            execute_sql_files(conn, GOLD_SQL)
            failures, _ = check_connection(conn)
            if failures:
                raise RuntimeError(f"Gold không đạt DQ; rollback: {failures}")
            conn.exec_driver_sql("DROP TABLE IF EXISTS ml.historical_predictions")
            conn.exec_driver_sql("DROP TABLE IF EXISTS ml.current_evaluation")
    finally:
        engine.dispose()
    print("Hoàn tất tầng Gold.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
