import sqlite3
import pandas as pd

pd.set_option("display.max_columns", None)
pd.set_option("display.width", 200)
conn = sqlite3.connect("retail.db")

# KPI 3: overall AOV (sum first, then divide)
aov = pd.read_sql("SELECT SUM(net_revenue) AS rev, SUM(order_count) AS orders FROM kpi_aov", conn)
print("KPI 3 - Overall AOV: £", round(aov["rev"][0] / aov["orders"][0], 2),
      "| orders:", int(aov["orders"][0]))

# KPI 4: per-customer totals
cust = pd.read_sql("""
    SELECT customer_id, SUM(net_revenue) AS total
    FROM kpi_customer_revenue
    GROUP BY customer_id
""", conn)
print("\nKPI 4 - Customers:", len(cust))
print("  Average per customer: £", round(cust["total"].mean(), 2))
print("  Median per customer:  £", round(cust["total"].median(), 2))
print("  Customers with negative total:", (cust["total"] < 0).sum())

# KPI 5: top 10 + description check
print("\nKPI 5 - Top 10 products:")
print(pd.read_sql("""
    SELECT revenue_rank, stock_code, description, ROUND(net_revenue, 2) AS net_revenue
    FROM kpi_top_products_all_time
    WHERE revenue_rank <= 10
    ORDER BY revenue_rank
""", conn).to_string(index=False))

multi = pd.read_sql("""
    SELECT COUNT(*) AS n FROM (
        SELECT stock_code FROM product_sales
        GROUP BY stock_code
        HAVING COUNT(DISTINCT description) > 1
    )
""", conn)
print("\nStock codes with more than one description:", multi["n"][0])

conn.close()