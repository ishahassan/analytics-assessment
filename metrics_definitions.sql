-- metrics_definitions.sql
-- Run automatically by pipeline.py. Rebuilds all views from the transactions table.
-- See decision_log.md and metrics_documentation.md for reasoning.

-- =============================================================
-- Base views
-- =============================================================

-- D4: product sales only (excludes shipping, fees, adjustments, gift vouchers)
DROP VIEW IF EXISTS product_sales;
CREATE VIEW product_sales AS
SELECT *
FROM transactions
WHERE is_product = 1;

-- D5: product sales with a known customer (for retention and customer revenue)
DROP VIEW IF EXISTS customer_sales;
CREATE VIEW customer_sales AS
SELECT *
FROM product_sales
WHERE customer_id IS NOT NULL;

-- =============================================================
-- KPI 1: Monthly Revenue
-- Grain: one row per month per country (M1)
-- =============================================================
DROP VIEW IF EXISTS kpi_monthly_revenue;
CREATE VIEW kpi_monthly_revenue AS
WITH last_date AS (
    SELECT MAX(invoice_date) AS max_date
    FROM transactions
)
SELECT
    p.invoice_month,
    p.country,
    SUM(CASE WHEN p.is_cancelled = 0 THEN p.revenue ELSE 0 END) AS gross_revenue,
    SUM(CASE WHEN p.is_cancelled = 1 THEN p.revenue ELSE 0 END) AS cancellations,
    SUM(p.revenue) AS net_revenue,
    -- D6: flag the final month if the data ends before its last day
    CASE
        WHEN p.invoice_month = strftime('%Y-%m', l.max_date)
         AND date(l.max_date) < date(l.max_date, 'start of month', '+1 month', '-1 day')
        THEN 1 ELSE 0
    END AS is_partial_month
FROM product_sales p
CROSS JOIN last_date l
GROUP BY p.invoice_month, p.country;

-- =============================================================
-- KPI 2: Customer Retention (month-over-month)
-- Of customers who purchased in a month, how many purchased again the next month.
-- Grain: one row per starting month per country (M1)
-- =============================================================
DROP VIEW IF EXISTS kpi_customer_retention;
CREATE VIEW kpi_customer_retention AS
WITH purchases AS (
    -- one row per customer per country per month with a real (non-cancelled) purchase
    SELECT DISTINCT customer_id, country, invoice_month
    FROM customer_sales
    WHERE is_cancelled = 0
),
buyers_by_month AS (
    -- one row per customer per month, any country (used to check "bought again")
    SELECT DISTINCT customer_id, invoice_month
    FROM purchases
),
complete_months AS (
    -- D6: only count a month as "next month" if it is a complete month
    SELECT DISTINCT invoice_month
    FROM kpi_monthly_revenue
    WHERE is_partial_month = 0
),
with_next AS (
    SELECT
        customer_id,
        country,
        invoice_month,
        strftime('%Y-%m', date(invoice_month || '-01', '+1 month')) AS next_month
    FROM purchases
)
SELECT
    w.invoice_month,
    w.country,
    COUNT(DISTINCT w.customer_id) AS active_customers,
    COUNT(DISTINCT b.customer_id) AS retained_customers
FROM with_next w
LEFT JOIN buyers_by_month b
    ON b.customer_id = w.customer_id
   AND b.invoice_month = w.next_month
WHERE w.next_month IN (SELECT invoice_month FROM complete_months)
GROUP BY w.invoice_month, w.country;

-- =============================================================
-- KPI 3: Average Order Value
-- AOV = net revenue / number of non-cancelled orders, computed AFTER filtering (M1)
-- Reuses KPI 1's net_revenue so revenue is defined once
-- =============================================================
DROP VIEW IF EXISTS kpi_aov;
CREATE VIEW kpi_aov AS
WITH orders AS (
    SELECT invoice_month, country, COUNT(DISTINCT invoice_no) AS order_count
    FROM product_sales
    WHERE is_cancelled = 0
    GROUP BY invoice_month, country
)
SELECT
    r.invoice_month,
    r.country,
    r.net_revenue,
    COALESCE(o.order_count, 0) AS order_count
FROM kpi_monthly_revenue r
LEFT JOIN orders o
    ON o.invoice_month = r.invoice_month
   AND o.country = r.country;

-- =============================================================
-- KPI 4: Observed Customer Revenue (CLV proxy)
-- Net revenue per known customer within the dataset
-- Grain: customer x month x country, so date and country filters work (M1)
-- =============================================================
DROP VIEW IF EXISTS kpi_customer_revenue;
CREATE VIEW kpi_customer_revenue AS
SELECT
    customer_id,
    invoice_month,
    country,
    SUM(revenue) AS net_revenue
FROM customer_sales
GROUP BY customer_id, invoice_month, country;

-- =============================================================
-- KPI 5: Top Products by Revenue
-- Grain: product x month x country; dashboard ranks AFTER filtering
-- =============================================================
DROP VIEW IF EXISTS kpi_product_revenue;
CREATE VIEW kpi_product_revenue AS
WITH product_names AS (
    -- one display name per stock_code (some codes have several descriptions)
    SELECT stock_code, MAX(description) AS description
    FROM product_sales
    GROUP BY stock_code
)
SELECT
    p.stock_code,
    n.description,
    p.invoice_month,
    p.country,
    SUM(p.revenue) AS net_revenue,
    SUM(p.quantity) AS net_quantity
FROM product_sales p
JOIN product_names n ON n.stock_code = p.stock_code
GROUP BY p.stock_code, n.description, p.invoice_month, p.country;

-- All-time ranking (the documented "Top Products" metric)
DROP VIEW IF EXISTS kpi_top_products_all_time;
CREATE VIEW kpi_top_products_all_time AS
SELECT
    stock_code,
    description,
    SUM(net_revenue) AS net_revenue,
    RANK() OVER (ORDER BY SUM(net_revenue) DESC) AS revenue_rank
FROM kpi_product_revenue
GROUP BY stock_code, description;