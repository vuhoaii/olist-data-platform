CREATE SCHEMA IF NOT EXISTS gold;
DROP TABLE IF EXISTS gold.fact_orders;

-- GRAIN: MỖI DÒNG = MỘT ĐƠN HÀNG (order_id là khóa chính).
-- Các item được gộp trước khi join để không nhân bản dòng.
CREATE TABLE gold.fact_orders AS
WITH items AS (
    SELECT
        order_id,
        COUNT(*)            AS item_count,
        SUM(price)          AS items_value,
        SUM(freight_value)  AS freight_value
    FROM silver.order_items
    GROUP BY order_id
)
SELECT
    o.order_id,
    o.customer_id,
    TO_CHAR(o.order_purchase_timestamp, 'YYYYMMDD')::INT AS order_date_key,
    o.order_status,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    COALESCE(i.item_count, 0)                            AS item_count,
    i.items_value,
    i.freight_value,
    -- Số ngày giao chính xác (có phần thập phân), không cắt cụt theo giờ.
    (EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_purchase_timestamp)) / 86400.0)::NUMERIC                                                    AS delivery_days,
    -- NULL = chưa giao, chưa đủ dữ liệu để kết luận trễ hay đúng hạn.
    CASE
        WHEN o.order_status IS DISTINCT FROM 'delivered' OR o.order_delivered_customer_date IS NULL OR o.order_estimated_delivery_date IS NULL THEN NULL
        ELSE o.order_delivered_customer_date::date > o.order_estimated_delivery_date::date
    END                                                  AS is_late,
    -- SLA theo ngày lịch: giao trong ngày dự kiến vẫn đúng hạn.
    CASE
        WHEN o.order_status IS DISTINCT FROM 'delivered' OR o.order_delivered_customer_date IS NULL OR o.order_estimated_delivery_date IS NULL THEN NULL
        ELSE GREATEST(
            0,
            (o.order_delivered_customer_date::date - o.order_estimated_delivery_date::date)::NUMERIC
        )
    END                                                  AS days_overdue
FROM silver.orders o
LEFT JOIN items i ON i.order_id = o.order_id;

ALTER TABLE gold.fact_orders ADD PRIMARY KEY (order_id);
CREATE INDEX idx_fact_orders_date ON gold.fact_orders (order_date_key);
CREATE INDEX idx_fact_orders_customer ON gold.fact_orders (customer_id);
