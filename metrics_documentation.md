# Metrics Documentation

All metrics read from the `product_sales` view (product rows only; see decision_log.md D4)
and are stored at month x country grain so dashboard filters work (M1). Ratios are computed
after filtering, never averaged.

## 1. Monthly Revenue

**Business definition:** Net revenue from product sales each month: what customers paid for
products, minus cancellations and returns processed that month.

**SQL logic:** View `kpi_monthly_revenue`, one row per month per country.
- `gross_revenue` = sum of revenue on non-cancelled rows
- `cancellations` = sum of revenue on cancelled rows (negative)
- `net_revenue` = gross_revenue + cancellations
- `is_partial_month` = 1 if it is the final month in the data and the data ends before that
  month's last day (detected in SQL, not hard-coded)

**Refresh:** Rebuilt every time `python pipeline.py` runs. The source is a static historical
file, so refreshes are manual. In production, a daily batch refresh would be sufficient for a
monthly metric.

**Caveats:**
- Excludes shipping, fees, discounts and manual adjustments (D4). This is product revenue,
  not total cash received.
- Cancellations reduce revenue in the month they were processed, not the month of the
  original sale. Some returns are for purchases made before Dec 2010 (outside the data).
- December 2011 is partial (data ends 2011-12-09) and is flagged; the dashboard's "current"
  value uses the latest complete month (November 2011).
- Three large data-entry errors were removed (D9). Smaller errors below the £20K scan
  threshold may remain.
- Gross revenue can be inflated by orders that were cancelled; net revenue is the headline
  number.

## 2. Customer Retention Rate

**Business definition:** Of the customers who made a purchase in a given month, the
percentage who made another purchase the following month.

**SQL logic:** View `kpi_customer_retention`, one row per starting month per country.
- A "purchase" = at least one non-cancelled product order by a known customer (`customer_sales`)
- `active_customers` = distinct customers who purchased in the month
- `retained_customers` = of those, distinct customers who purchased in the next month (in any country)
- Retention % = SUM(retained_customers) / SUM(active_customers), computed after filtering

**Refresh:** Rebuilt on every `python pipeline.py` run. Monthly metric; a daily batch refresh is sufficient in production.

**Caveats:**
- Only covers customers with a CustomerID (~85% of revenue). Guest buyers can't be tracked.
- A month only counts as "next month" if it is complete, so the series runs Dec 2010 - Oct 2011.
  Nov 2011 is excluded because Dec 2011 is partial. The latest value is Oct 2011 (Oct customers who returned in Nov).
- Month-over-month only: a customer who buys in March and May counts as not retained for March.
- 8 customers appear under more than one country and may be double-counted when countries are combined (M1).
- Dec 2010 includes customers who may have bought before the data starts; we can't see their earlier history.

## 3. Average Order Value (AOV)

**Business definition:** Average net product revenue per order.

**SQL logic:** View `kpi_aov`, one row per month per country, storing `net_revenue` (reused
from `kpi_monthly_revenue`) and `order_count` (distinct non-cancelled invoices).
AOV = SUM(net_revenue) / SUM(order_count), computed after filtering. Never averaged across rows.

**Refresh:** Rebuilt on every `python pipeline.py` run.

**Caveats:**
- Cancellations reduce revenue but don't count as orders; a return processed in a later month
  lowers that month's AOV.
- AOV is high (£492.28 overall), consistent with many wholesale customers; a few very large
  orders pull it up.
- The partial Dec 2011 month is included: an average isn't distorted by a short month.
- Includes guest orders (no CustomerID).

## 4. Observed Customer Revenue (CLV proxy)

**Business definition:** Total net product revenue each known customer generated within the
dataset (Dec 2010 - Dec 2011). "Observed" because it only counts purchases we can see; it is
not a prediction of future value.

**SQL logic:** View `kpi_customer_revenue`, one row per customer per month per country
(from `customer_sales`). The dashboard sums per customer after filtering, then shows the
average and median.

**Refresh:** Rebuilt on every `python pipeline.py` run.

**Caveats:**
- Known customers only (~85% of revenue).
- Skewed: average £1,886.38 vs. median £642.77 across 4,361 customers, so the median better
  represents a typical customer.
- 30 customers have a negative total (returns exceeded purchases, likely for items bought
  before the data starts). Kept as-is rather than hidden.
- Customers who started buying before Dec 2010 or continued after Dec 2011 are undercounted:
  this is a one-year window, not lifetime value.

## 5. Top Products by Revenue

**Business definition:** Products ranked by total net revenue contribution.

**SQL logic:** View `kpi_product_revenue` at product x month x country grain (the dashboard
ranks after filtering); `kpi_top_products_all_time` ranks all products with RANK().
Grouped by `stock_code`; one display name per code via MAX(description).

**Refresh:** Rebuilt on every `python pipeline.py` run.

**Caveats:**
- Ranked by net revenue (returns subtract), so cancelled orders can't inflate a product.
- 217 stock codes have more than one description; MAX() picks one name arbitrarily. Revenue
  is unaffected since grouping is by code.
- Excludes non-product codes (D4) and known data-entry errors (D9).