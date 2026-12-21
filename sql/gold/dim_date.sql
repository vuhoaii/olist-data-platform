CREATE SCHEMA IF NOT EXISTS gold;
DROP TABLE IF EXISTS gold.dim_date;

CREATE TABLE gold.dim_date AS
SELECT
    TO_CHAR(d, 'YYYYMMDD')::INT                         AS date_key,
    d::DATE                                             AS full_date,
    EXTRACT(YEAR FROM d)::INT                           AS year,
    EXTRACT(MONTH FROM d)::INT                          AS month,
    EXTRACT(QUARTER FROM d)::INT                        AS quarter,
    EXTRACT(DOW FROM d)::INT                            AS day_of_week,
    EXTRACT(DOW FROM d) IN (0, 6)                       AS is_weekend
FROM generate_series(
    (SELECT MIN(order_purchase_timestamp)::DATE FROM silver.orders),
    (SELECT MAX(order_purchase_timestamp)::DATE FROM silver.orders),
    '1 day'
) AS d;

ALTER TABLE gold.dim_date ADD PRIMARY KEY (date_key);
