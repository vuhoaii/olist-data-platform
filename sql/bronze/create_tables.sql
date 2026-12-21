-- BRONZE: dữ liệu thô, giữ nguyên dạng TEXT từ CSV.
-- Cột _loaded_at ghi lại thời điểm nạp (mặc định do Postgres điền).
CREATE SCHEMA IF NOT EXISTS bronze;

CREATE TABLE IF NOT EXISTS bronze.orders (
    order_id TEXT, customer_id TEXT, order_status TEXT,
    order_purchase_timestamp TEXT, order_approved_at TEXT,
    order_delivered_carrier_date TEXT, order_delivered_customer_date TEXT,
    order_estimated_delivery_date TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bronze.order_items (
    order_id TEXT, order_item_id TEXT, product_id TEXT, seller_id TEXT,
    shipping_limit_date TEXT, price TEXT, freight_value TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bronze.customers (
    customer_id TEXT, customer_unique_id TEXT, customer_zip_code_prefix TEXT,
    customer_city TEXT, customer_state TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bronze.products (
    product_id TEXT, product_category_name TEXT, product_name_lenght TEXT,
    product_description_lenght TEXT, product_photos_qty TEXT, product_weight_g TEXT,
    product_length_cm TEXT, product_height_cm TEXT, product_width_cm TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bronze.sellers (
    seller_id TEXT, seller_zip_code_prefix TEXT, seller_city TEXT, seller_state TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bronze.order_payments (
    order_id TEXT, payment_sequential TEXT, payment_type TEXT,
    payment_installments TEXT, payment_value TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bronze.order_reviews (
    review_id TEXT, order_id TEXT, review_score TEXT, review_comment_title TEXT,
    review_comment_message TEXT, review_creation_date TEXT, review_answer_timestamp TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bronze.geolocation (
    geolocation_zip_code_prefix TEXT, geolocation_lat TEXT, geolocation_lng TEXT,
    geolocation_city TEXT, geolocation_state TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bronze.category_translation (
    product_category_name TEXT, product_category_name_english TEXT,
    _loaded_at TIMESTAMPTZ DEFAULT now()
);

-- Bảo đảm cột _loaded_at tồn tại nếu bảng đã được tạo từ phiên bản cũ.
ALTER TABLE bronze.orders ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE bronze.order_items ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE bronze.customers ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE bronze.products ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE bronze.sellers ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE bronze.order_payments ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE bronze.order_reviews ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE bronze.geolocation ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE bronze.category_translation ADD COLUMN IF NOT EXISTS _loaded_at TIMESTAMPTZ DEFAULT now();
