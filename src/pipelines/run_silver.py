"""Tầng Silver: ép kiểu, chuẩn hóa, loại trùng."""
import sys

from src.utils.db_utils import get_db_engine, execute_sql_files

SILVER_SQL = [
    "sql/silver/clean_orders.sql",
    "sql/silver/clean_order_items.sql",
    "sql/silver/clean_customers.sql",
]


def main() -> int:
    print("Bắt đầu tầng Silver ...")
    engine = get_db_engine()
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(20261205)")
            execute_sql_files(conn, SILVER_SQL)
            conn.exec_driver_sql("DROP TABLE IF EXISTS ml.historical_predictions")
            conn.exec_driver_sql("DROP TABLE IF EXISTS ml.current_evaluation")
    finally:
        engine.dispose()
    print("Hoàn tất tầng Silver.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
