"""Transactional full refresh of all nine raw CSV tables."""
import sys
import csv
from itertools import islice
import pandas as pd
from src.utils.db_utils import PROJECT_ROOT, get_db_engine, execute_sql_files

FILES_TO_LOAD = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv"
}



CSV_COLUMNS = {'orders': ['order_id', 'customer_id', 'order_status', 'order_purchase_timestamp', 'order_approved_at', 'order_delivered_carrier_date', 'order_delivered_customer_date', 'order_estimated_delivery_date'], 'order_items': ['order_id', 'order_item_id', 'product_id', 'seller_id', 'shipping_limit_date', 'price', 'freight_value'], 'customers': ['customer_id', 'customer_unique_id', 'customer_zip_code_prefix', 'customer_city', 'customer_state'], 'products': ['product_id', 'product_category_name', 'product_name_lenght', 'product_description_lenght', 'product_photos_qty', 'product_weight_g', 'product_length_cm', 'product_height_cm', 'product_width_cm'], 'sellers': ['seller_id', 'seller_zip_code_prefix', 'seller_city', 'seller_state'], 'order_payments': ['order_id', 'payment_sequential', 'payment_type', 'payment_installments', 'payment_value'], 'order_reviews': ['review_id', 'order_id', 'review_score', 'review_comment_title', 'review_comment_message', 'review_creation_date', 'review_answer_timestamp'], 'geolocation': ['geolocation_zip_code_prefix', 'geolocation_lat', 'geolocation_lng', 'geolocation_city', 'geolocation_state'], 'category_translation': ['product_category_name', 'product_category_name_english']}

def source_paths(raw_dir):
    paths = {table: raw_dir / filename for table, filename in FILES_TO_LOAD.items()}
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("Thiếu CSV: " + ", ".join(missing))
    return paths


def csv_frames(path, columns):
    """Validate exact header and logical record width, including multiline quoted fields."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        header = next(reader, [])
        if len(header) != len(columns) or set(header) != set(columns):
            raise ValueError(f"CSV sai cấu trúc: {path}; expected={columns}; actual={header}")
        while rows := list(islice(reader, 10000)):
            if any(len(row) != len(header) for row in rows):
                raise ValueError(f"CSV sai số cột: {path}; near line {reader.line_num}")
            yield pd.DataFrame(rows, columns=header).replace("", None)


def load_connection(conn, paths):
    execute_sql_files(conn, ["sql/bronze/create_tables.sql"])
    counts = {}
    for table, path in paths.items():
        conn.exec_driver_sql(f"TRUNCATE TABLE bronze.{table}")
        count = 0
        for frame in csv_frames(path, CSV_COLUMNS[table]):
            frame.to_sql(table, conn, schema="bronze", if_exists="append", index=False, chunksize=1000)
            count += len(frame)
        if count == 0:
            raise ValueError(f"CSV rỗng: {path}")
        counts[table] = count
        print(f"bronze.{table}: {count} dòng")
    return counts


def load(engine, raw_dir):
    paths = source_paths(raw_dir)
    with engine.begin() as conn:
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(20261205)")
        load_connection(conn, paths)
        conn.exec_driver_sql("DROP TABLE IF EXISTS ml.historical_predictions")
        conn.exec_driver_sql("DROP TABLE IF EXISTS ml.current_evaluation")


def main():
    engine = get_db_engine()
    try:
        load(engine, PROJECT_ROOT / "data" / "raw")
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
