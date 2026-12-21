"""Test SQL Silver/Gold và validation trên Postgres thật với dữ liệu mẫu nhỏ.

Chỉ chạy khi có biến môi trường TEST_DATABASE_URL (CI đã cấu hình sẵn).
CẢNH BÁO: test sẽ xóa các schema bronze/silver/gold trong database đó,
vì vậy KHÔNG trỏ vào database thật của bạn. Dùng một database riêng, ví dụ olist_test.
"""
import os

import pytest
from sqlalchemy import create_engine, text

from src.pipelines import run_gold, run_silver, validate_gold
from src.utils.db_utils import run_sql_files

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Cần TEST_DATABASE_URL (database test riêng)"
)

ORDERS = [
    # order_id, customer_id, status, purchase, delivered, estimated
    ("o1", "c1", "delivered", "2017-01-01 10:00:00", "2017-01-11 10:00:00", "2017-01-20 00:00:00"),
    ("o2", "c2", "delivered", "2017-02-01 00:00:00", "2017-02-20 12:00:00", "2017-02-15 00:00:00"),
    ("o3", "c3", "shipped", "2017-03-01 08:00:00", None, "2017-03-15 00:00:00"),
    ("o4", "c4", "canceled", "2017-03-05 09:00:00", None, "2017-03-20 00:00:00"),
    # dòng trùng của o2 trong bronze: Silver phải loại bỏ
    ("o2", "c2", "delivered", "2017-02-01 00:00:00", "2017-02-20 12:00:00", "2017-02-15 00:00:00"),
]
ITEMS = [
    ("o1", "1", "p1", "s1", "2017-01-03 00:00:00", "10.00", "2.00"),
    ("o1", "2", "p2", "s1", "2017-01-03 00:00:00", "10.00", "2.00"),
    ("o2", "1", "p1", "s1", "2017-02-03 00:00:00", "100.00", "20.00"),
    ("o3", "1", "p3", "s2", "2017-03-03 00:00:00", "50.00", "5.00"),
]
CUSTOMERS = [
    ("c1", "u1", "01000", "sao paulo", "sp"),
    ("c2", "u2", "02000", "rio de janeiro", "rj"),
    ("c3", "u3", "03000", "curitiba", "pr"),
    ("c4", "u4", "04000", "salvador", "ba"),
]


@pytest.fixture()
def engine():
    eng = create_engine(os.environ["TEST_DATABASE_URL"])
    if not eng.url.database.endswith("_test"):
        eng.dispose()
        pytest.fail("TEST_DATABASE_URL must point to a dedicated database ending in _test")
    with eng.begin() as conn:
        for schema in ("bronze", "silver", "gold"):
            conn.exec_driver_sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    run_sql_files(eng, ["sql/bronze/create_tables.sql"])
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO bronze.orders (order_id, customer_id, order_status, order_purchase_timestamp,"
                " order_delivered_customer_date, order_estimated_delivery_date)"
                " VALUES (:a, :b, :c, :d, :e, :f)"
            ),
            [dict(zip("abcdef", row)) for row in ORDERS],
        )
        conn.execute(
            text(
                "INSERT INTO bronze.order_items (order_id, order_item_id, product_id, seller_id,"
                " shipping_limit_date, price, freight_value) VALUES (:a, :b, :c, :d, :e, :f, :g)"
            ),
            [dict(zip("abcdefg", row)) for row in ITEMS],
        )
        conn.execute(
            text(
                "INSERT INTO bronze.customers (customer_id, customer_unique_id, customer_zip_code_prefix,"
                " customer_city, customer_state) VALUES (:a, :b, :c, :d, :e)"
            ),
            [dict(zip("abcde", row)) for row in CUSTOMERS],
        )
    run_sql_files(eng, run_silver.SILVER_SQL)
    run_sql_files(eng, run_gold.GOLD_SQL)
    yield eng
    eng.dispose()


def fact(engine, order_id):
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM gold.fact_orders WHERE order_id = :o"), {"o": order_id}
        ).mappings().one()
    return dict(row)


def test_silver_removes_duplicate_orders(engine):
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM silver.orders")).scalar() == 4


def test_fact_grain_is_one_row_per_order(engine):
    with engine.connect() as conn:
        total = conn.execute(text("SELECT COUNT(*) FROM gold.fact_orders")).scalar()
        distinct = conn.execute(text("SELECT COUNT(DISTINCT order_id) FROM gold.fact_orders")).scalar()
    assert total == distinct == 4


def test_multi_item_order_is_aggregated(engine):
    row = fact(engine, "o1")
    assert row["item_count"] == 2
    assert float(row["items_value"]) == 20.0
    assert float(row["freight_value"]) == 4.0


def test_on_time_order(engine):
    row = fact(engine, "o1")
    assert row["is_late"] is False
    assert float(row["delivery_days"]) == 10.0
    assert float(row["days_overdue"]) == 0.0


def test_late_order_keeps_fractional_days(engine):
    row = fact(engine, "o2")
    assert row["is_late"] is True
    assert float(row["delivery_days"]) == 19.5  # không bị cắt cụt theo giờ
    assert float(row["days_overdue"]) == 5


def test_undelivered_order_has_null_is_late(engine):
    row = fact(engine, "o3")
    assert row["is_late"] is None
    assert row["delivery_days"] is None
    assert row["days_overdue"] is None


def test_order_without_items_is_kept(engine):
    row = fact(engine, "o4")
    assert row["item_count"] == 0
    assert row["items_value"] is None


def test_validation_passes_on_clean_data(engine):
    failures, _ = validate_gold.run_checks(engine)
    assert failures == []


def test_validation_catches_negative_delivery_days(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE gold.fact_orders SET delivery_days = -1 WHERE order_id = 'o1'")
    failures, _ = validate_gold.run_checks(engine)
    assert any("delivery_days" in name for name, _ in failures)


def test_validation_catches_delivered_without_date(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE gold.fact_orders SET order_status = 'delivered' WHERE order_id = 'o3'")
    failures, _ = validate_gold.run_checks(engine)
    assert any("thiếu ngày giao" in name for name, _ in failures)


def test_missing_estimated_date_is_unknown(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE silver.orders SET order_estimated_delivery_date = NULL WHERE order_id = 'o1'")
    run_sql_files(engine, run_gold.GOLD_SQL)
    row = fact(engine, 'o1')
    assert row['is_late'] is None
    assert row['days_overdue'] is None
    failures, _ = validate_gold.run_checks(engine)
    assert any('thiếu ngày giao' in name for name, _ in failures)


def test_same_calendar_day_is_on_time(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE silver.orders SET order_estimated_delivery_date = order_delivered_customer_date - interval '1 minute' WHERE order_id = 'o1'")
    run_sql_files(engine, run_gold.GOLD_SQL)
    row = fact(engine, 'o1')
    assert row['is_late'] is False
    assert float(row['days_overdue']) == 0


def test_non_delivered_with_actual_date_is_not_evaluable(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE silver.orders SET order_status = 'shipped' WHERE order_id = 'o1'")
    run_sql_files(engine, run_gold.GOLD_SQL)
    assert fact(engine, 'o1')['is_late'] is None
    failures, _ = validate_gold.run_checks(engine)
    assert any('lại có ngày giao' in name for name, _ in failures)


def test_typed_item_key_deduplication(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO bronze.order_items (order_id, order_item_id, price, freight_value) VALUES ('o1', '01', '10.00', '2.00')")
    run_sql_files(engine, run_silver.SILVER_SQL)
    run_sql_files(engine, run_gold.GOLD_SQL)
    assert fact(engine, 'o1')['item_count'] == 2


def test_empty_fact_fails_validation(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql('TRUNCATE gold.fact_orders, silver.orders, silver.order_items')
    failures, _ = validate_gold.run_checks(engine)
    assert any('không rỗng' in name for name, _ in failures)


def test_failed_gold_keeps_previous_fact(engine, monkeypatch):
    monkeypatch.setattr(run_gold, 'get_db_engine', lambda: engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE silver.orders SET customer_id = 'missing' WHERE order_id = 'o1'")
    with pytest.raises(RuntimeError, match='rollback'):
        run_gold.main()
    assert fact(engine, 'o1')['customer_id'] == 'c1'
