DROP TABLE IF EXISTS silver.customers;

CREATE TABLE silver.customers AS
SELECT DISTINCT ON (NULLIF(TRIM(customer_id), ''))
    NULLIF(TRIM(customer_id), '') AS customer_id,
    customer_unique_id,
    customer_zip_code_prefix,
    INITCAP(TRIM(customer_city))   AS customer_city,
    UPPER(TRIM(customer_state))    AS customer_state
FROM bronze.customers b
WHERE NULLIF(TRIM(customer_id), '') IS NOT NULL
ORDER BY NULLIF(TRIM(customer_id), ''), _loaded_at DESC NULLS LAST, to_jsonb(b)::text;