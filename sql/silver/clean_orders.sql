CREATE SCHEMA IF NOT EXISTS silver;

DROP TABLE IF EXISTS silver.orders;

-- SILVER: ép kiểu, chuẩn hóa chuỗi, loại bản ghi trùng order_id.
-- Lưu ý: CAST sang TIMESTAMP sẽ BÁO LỖI nếu giá trị sai định dạng
-- (không tự trả về NULL). Chuỗi rỗng được đổi thành NULL trước khi ép kiểu.
CREATE TABLE silver.orders AS
SELECT DISTINCT ON (NULLIF(TRIM(order_id), ''))
    NULLIF(TRIM(order_id), '') AS order_id,
    NULLIF(TRIM(customer_id), '') AS customer_id,
    LOWER(TRIM(order_status)) AS order_status,
    NULLIF(TRIM(order_purchase_timestamp), '')::TIMESTAMP        AS order_purchase_timestamp,
    NULLIF(TRIM(order_approved_at), '')::TIMESTAMP               AS order_approved_at,
    NULLIF(TRIM(order_delivered_carrier_date), '')::TIMESTAMP    AS order_delivered_carrier_date,
    NULLIF(TRIM(order_delivered_customer_date), '')::TIMESTAMP   AS order_delivered_customer_date,
    NULLIF(TRIM(order_estimated_delivery_date), '')::TIMESTAMP   AS order_estimated_delivery_date
FROM bronze.orders b
WHERE NULLIF(TRIM(order_id), '') IS NOT NULL
ORDER BY NULLIF(TRIM(order_id), ''), _loaded_at DESC NULLS LAST, to_jsonb(b)::text;
