CREATE SCHEMA IF NOT EXISTS gold;
DROP TABLE IF EXISTS gold.dim_customer;

CREATE TABLE gold.dim_customer AS
SELECT
    customer_id,
    customer_unique_id,
    customer_city,
    customer_state
FROM silver.customers;

ALTER TABLE gold.dim_customer ADD PRIMARY KEY (customer_id);
