DROP TABLE IF EXISTS silver.order_items;

CREATE TABLE silver.order_items AS
SELECT DISTINCT ON (NULLIF(TRIM(order_id), ''), NULLIF(TRIM(order_item_id), '')::INTEGER)
    NULLIF(TRIM(order_id), '') AS order_id,
    NULLIF(TRIM(order_item_id), '')::INTEGER            AS order_item_id,
    product_id,
    seller_id,
    NULLIF(TRIM(shipping_limit_date), '')::TIMESTAMP    AS shipping_limit_date,
    NULLIF(TRIM(price), '')::NUMERIC(12, 2)             AS price,
    NULLIF(TRIM(freight_value), '')::NUMERIC(12, 2)     AS freight_value
FROM bronze.order_items b
WHERE NULLIF(TRIM(order_id), '') IS NOT NULL
ORDER BY NULLIF(TRIM(order_id), ''), NULLIF(TRIM(order_item_id), '')::INTEGER, _loaded_at DESC NULLS LAST, to_jsonb(b)::text;