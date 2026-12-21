"""Kiểm tra chất lượng dữ liệu tầng Gold (fail-fast).

Có hai loại kiểm tra:
  * Cấu trúc (ngưỡng 0): sai là pipeline có lỗi -> dừng ngay.
  * Bất thường dữ liệu nguồn: cho phép tối đa MAX_ANOMALY_RATE số đơn,
    ngưỡng chính sách, chưa xác nhận trên bộ dữ liệu thật trong bản này.
"""
import sys

from sqlalchemy import text

from src.utils.db_utils import get_db_engine

MAX_ANOMALY_RATE = 0.001  # 0,1% tổng số đơn

# (tên, câu SQL đếm số dòng VI PHẠM, loại: "structural" | "anomaly")
CHECKS = [
    ("Khóa nguồn không rỗng", """SELECT
        (SELECT COUNT(*) FROM bronze.orders WHERE NULLIF(TRIM(order_id), '') IS NULL) +
        (SELECT COUNT(*) FROM bronze.customers WHERE NULLIF(TRIM(customer_id), '') IS NULL) +
        (SELECT COUNT(*) FROM bronze.order_items WHERE NULLIF(TRIM(order_id), '') IS NULL OR NULLIF(TRIM(order_item_id), '') IS NULL)""", "structural"),
    ("Nhãn SLA theo ngày lịch", """SELECT COUNT(*) FROM gold.fact_orders WHERE
        is_late IS DISTINCT FROM CASE WHEN order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL AND order_estimated_delivery_date IS NOT NULL
        THEN order_delivered_customer_date::date > order_estimated_delivery_date::date ELSE NULL END""", "structural"),
    ("Số ngày quá hạn đúng SLA", """SELECT COUNT(*) FROM gold.fact_orders WHERE
        days_overdue IS DISTINCT FROM CASE WHEN order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL AND order_estimated_delivery_date IS NOT NULL
        THEN GREATEST(0, order_delivered_customer_date::date - order_estimated_delivery_date::date)::numeric ELSE NULL END""", "structural"),
    ("Fact không rỗng", "SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END FROM gold.fact_orders", "structural"),
    ("Item không thiếu khóa hoặc tiền và không âm", """SELECT COUNT(*) FROM silver.order_items
        WHERE order_item_id IS NULL OR price IS NULL OR freight_value IS NULL OR price < 0 OR freight_value < 0""", "structural"),
    ("Item không mồ côi", """SELECT COUNT(*) FROM silver.order_items i LEFT JOIN silver.orders o USING (order_id)
        WHERE o.order_id IS NULL""", "structural"),
    (
        "order_id không NULL",
        "SELECT COUNT(*) FROM gold.fact_orders WHERE order_id IS NULL",
        "structural",
    ),
    (
        "order_id là duy nhất (đúng grain một dòng một đơn)",
        "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM gold.fact_orders",
        "structural",
    ),
    (
        "Số dòng gold.fact_orders bằng silver.orders",
        """SELECT ABS((SELECT COUNT(*) FROM gold.fact_orders)
                    - (SELECT COUNT(*) FROM silver.orders))""",
        "structural",
    ),
    (
        "Mọi đơn đều có khách hàng trong dim_customer",
        """SELECT COUNT(*) FROM gold.fact_orders f
           LEFT JOIN gold.dim_customer c ON c.customer_id = f.customer_id
           WHERE c.customer_id IS NULL""",
        "structural",
    ),
    (
        "Mọi đơn đều có ngày mua hợp lệ trong dim_date",
        """SELECT COUNT(*) FROM gold.fact_orders f
           LEFT JOIN gold.dim_date d ON d.date_key = f.order_date_key
           WHERE d.date_key IS NULL""",
        "structural",
    ),
    (
        "Giá trị tiền không âm",
        """SELECT COUNT(*) FROM gold.fact_orders
           WHERE items_value < 0 OR freight_value < 0""",
        "structural",
    ),
    (
        "delivery_days không âm",
        "SELECT COUNT(*) FROM gold.fact_orders WHERE delivery_days < 0",
        "structural",
    ),
    (
        "is_late nhất quán với days_overdue",
        """SELECT COUNT(*) FROM gold.fact_orders
           WHERE (is_late IS TRUE AND (days_overdue IS NULL OR days_overdue <= 0))
              OR (is_late IS FALSE AND days_overdue IS DISTINCT FROM 0)
              OR (is_late IS NULL AND days_overdue IS NOT NULL)""",
        "structural",
    ),
    (
        "Đơn 'delivered' nhưng thiếu ngày giao",
        """SELECT COUNT(*) FROM gold.fact_orders
           WHERE order_status = 'delivered' AND (order_delivered_customer_date IS NULL OR order_estimated_delivery_date IS NULL)""",
        "anomaly",
    ),
    (
        "Đơn chưa 'delivered' nhưng lại có ngày giao",
        """SELECT COUNT(*) FROM gold.fact_orders
           WHERE order_status IS DISTINCT FROM 'delivered' AND order_delivered_customer_date IS NOT NULL""",
        "anomaly",
    ),
]


def check_connection(conn):
    """Run DQ within an existing transaction (including an unpublished Gold build)."""
    failures, warnings = [], []
    total = conn.execute(text("SELECT COUNT(*) FROM gold.fact_orders")).scalar() or 0
    allowed_anomalies = int(total * MAX_ANOMALY_RATE)
    for name, sql, kind in CHECKS:
        violations = conn.execute(text(sql)).scalar() or 0
        limit = 0 if kind == "structural" else allowed_anomalies
        status = "OK " if violations <= limit else "LỖI"
        print(f"[{status}] {name}: {violations} vi phạm (cho phép {limit})")
        if violations > limit:
            failures.append((name, violations))
        elif violations > 0:
            warnings.append((name, violations))
    return failures, warnings


def run_checks(engine):
    with engine.connect() as conn:
        return check_connection(conn)


def main() -> int:
    print("Đang kiểm tra chất lượng dữ liệu (Gold) ...")
    failures, warnings = run_checks(get_db_engine())
    if warnings:
        print(f"Cảnh báo: {len(warnings)} bất thường nhỏ trong dữ liệu nguồn (trong ngưỡng).")
    if failures:
        print(f"THẤT BẠI: {len(failures)} kiểm tra không đạt.")
        return 1
    print("Tất cả kiểm tra đạt.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
