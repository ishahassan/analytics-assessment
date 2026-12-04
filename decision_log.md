# Decision Log

## Setup

**D0.1 Tools: Python + SQLite + Streamlit**
- Why: I already know SQLite and Streamlit, so I could spend my limited time on data correctness instead of learning new tools.
- Trade-off: SQLite is slower for big analytical queries and its date handling is clunky (uses strftime). Fine at 540K rows.
- With more time / at scale: move to DuckDB or a real warehouse like BigQuery.

**D0.2 Data source: UCI, not Kaggle**
- Why: UCI matches the assignment's description exactly (2010-2011, ~540K rows, 8 columns) and downloads without an account, so the reviewer can run the pipeline easily.
- The Kaggle page describes two years of data, which suggests it may be the larger "Online Retail II" version with different column names.

**D0.3 Explored the raw data before writing any cleaning code**
- 541,909 rows, 8 columns (matches the PDF)
- Dates: 2010-12-01 to 2011-12-09, so Dec 2011 is a partial month (9 days)
- 135,080 rows (~25%) have no CustomerID
- 9,288 cancellation rows (InvoiceNo starts with "C")
- 10,624 rows with Quantity <= 0, so ~1,300 negatives are NOT cancellations
- 2,517 rows with UnitPrice <= 0
- 5,268 exact duplicate rows
- 1,454 missing Descriptions (they look like zero-price adjustment rows)
- Some stock codes are fees or adjustments, not products (POST, D, M, BANK CHARGES, etc.)

## Cleaning

**D1 Cancellations: keep, flag with is_cancelled, subtract from net revenue**
- How they work: a cancellation is a separate row with InvoiceNo starting with "C" and a negative Quantity. It does not reference the original invoice.
- Options considered:
  - A) Drop them: rejected. Gives gross revenue, but the PDF asks for net.
  - B) Keep and flag: chosen. Matches "net revenue," keeps everything visible, and metrics can filter on the flag.
  - C) Match to original orders: deferred. No link field, so matching would be guesswork and too slow for the timebox.
- Caveats: returns reduce revenue in the month they were processed, not the month of the original sale. Some returns are for purchases made before Dec 2010, so they subtract revenue that isn't in the data.
- Next step with more time: try matching on customer + product + quantity.

**D2 Zero-price rows: drop all rows where UnitPrice == 0 (2,515 rows)**
- How they work: revenue = Quantity x UnitPrice, so a £0 row never adds revenue. Most have no description and no customer, so they look like warehouse adjustments (damaged/lost stock, recounts).
- Evidence I checked before deciding:
  - All ~1,300 negative-quantity rows that are NOT cancellations have UnitPrice = 0, so they're bookkeeping, not returns.
  - 40 of the 2,515 zero-price rows have a CustomerID (possibly free gifts/promos).
- Options considered:
  - A) Drop: chosen. No metric needs them; keeps AOV, product quantities, and retention clean.
  - B) Keep with an is_adjustment flag: rejected. Every metric would have to remember to filter them, and forgetting once would quietly distort AOV (a £0 "order").
- Why dropping the 40 customer rows is fine: they add no revenue, and receiving a free item isn't a purchase, so excluding them is more correct for retention.
- Revenue impact: £0 by definition.
- Found along the way: 2 rows with NEGATIVE price ("Adjust bad debt", -£11,062.06 each, InvoiceNo starts with "A"). These are accounting write-offs, handled in D4 (non-product codes). InvoiceNo prefixes include "A", not just "C".

**Principle: drop vs. flag**
- Drop rows that NO metric should ever use (zero-price rows, duplicates). Dropping once in the pipeline means no query can accidentally count them.
- Flag rows that SOME metrics need and others don't (cancellations: net revenue includes them, order counts may not).
- Why: a flag means every query has to remember a WHERE filter. Forgetting one gives a silently wrong number with no error.

**D3 Exact duplicates: drop, keeping one copy (5,268 extra rows)**
- How they work: all 8 columns identical, including the timestamp to the minute. Could be a recording/export error OR a real repeat line on the same invoice. The data can't tell us which.
- Measured impact before deciding:
  - £21,741 of £9,747,748 total revenue (0.22%)
  - 37 of the duplicates are cancellations (dropping those slightly raises revenue)
- Options considered:
  - A) Drop: chosen. Standard practice, avoids double-counting, and errs toward slightly under-reporting rather than inflating.
  - B) Keep all: rejected. If they're errors, revenue, AOV, and rankings are inflated.
  - C) Flag: rejected. No metric wants them, so a flag only adds risk (see principle above).
- Caveat: if some duplicates were real sales, revenue is under-reported by at most ~0.2%.

**Principle: when uncertain, don't overstate revenue**
- If the data can't tell me which interpretation is right, I pick the one that can't inflate revenue.
- Why: an overstated number leads to worse decisions than a slightly conservative one.
- Applied in: D3 (dropped duplicates).

**D4 Non-product codes: flag with is_product = FALSE using an explicit list; exclude from revenue and product metrics**
- Non-product list: POST, DOT, C2 (shipping); AMAZONFEE, BANK CHARGES, CRUK (fees); M, m, B, D, S (adjustments, discounts, samples); gift_0001_* (gift vouchers)
- Why an explicit list, not a pattern: some odd codes are real products (DCGS items like dog collars, PADS, DCGSSBOY/GIRL party bags). A pattern rule would wrongly drop them.
- Measured amounts:
  - Shipping charged to customers: ~ +£279K
  - Fees (AMAZONFEE alone is -£221,520): ~ -£237K
  - Adjustments/discounts/samples: ~ -£88K
  - Gift vouchers: ~ +£686 (excluded: not earned until redeemed)
- Options considered:
  - A) Drop entirely: rejected. Loses a record of real shipping income.
  - B) Include in revenue: rejected. Mixes ~£237K of business costs (fees) into a revenue number.
  - C) Flag and exclude from revenue and products: chosen. Revenue = "net revenue from product sales," a clear, explainable definition.
- Note on my conservative principle: C is ~£46K (~0.5%) higher than B. That principle is for uncertainty; this is a definition question. Fees are costs, not reduced sales.
- Implementation: rows stay in the cleaned table with a flag; one view (product_sales) applies the filter once, so no metric can forget it.
- "A" invoices: 3 bad-debt rows (+£11,062, -£11,062, -£11,062; net -£11,062), all code B, so excluded by the list.
- Caveat: revenue excludes shipping income. A separate shipping metric would be a next step.

"I excluded non-product codes because fees are expenses, not revenue, and mixing them in would make the revenue number wrong, not conservative."

**D5 Missing CustomerID: keep rows; include in revenue, AOV, products, and country; exclude only from customer metrics**
- How it works: ~25% of rows have no CustomerID (likely guest checkouts or unrecorded customers). They're real sales with invoices, products, prices, and countries. We just don't know who bought.
- Measured after D2-D4 (531,208 rows remain):
  - 131,549 rows with no CustomerID (24.8% of rows)
  - £1,505,841 of revenue (15.4% of revenue), so guest orders are smaller on average
- Options considered:
  - A) Drop them: rejected. Throws away £1.5M of real sales and badly understates revenue.
  - B) Keep; exclude only from customer metrics: chosen. Each metric uses all data it validly can.
  - C) Invent IDs (e.g., invoice = customer): rejected. Fabricates one-time customers and artificially lowers retention.
- Implementation: customer metrics read from a view that only includes rows with a CustomerID, so the filter is written once.
- Caveat: Retention and Observed Customer Revenue cover ~85% of revenue, not all of it. Guest buyers can't be tracked across months.
- Note: 85% is share of REVENUE, not users. Guest buyers can't be counted at all (no ID). Customer metrics describe known customers, who may behave differently from guests.
- Possible next step: compare guest vs. known-customer order sizes.

**D6 Partial final month (Dec 2011): keep the data; mark the month as incomplete in monthly metrics**
- How it works: data ends 2011-12-09, so Dec 2011 has ~9 days vs. full months elsewhere.
- Problems if ignored: Monthly Revenue shows a fake crash; Nov -> Dec 2011 retention looks artificially low (customers had only 9 days to return).
- Options considered:
  - A) Drop Dec 2011: rejected. Loses real sales from all-time totals.
  - B) Keep; flag as partial in monthly metrics: chosen. Totals stay accurate and trends aren't misleading.
  - C) Do nothing: rejected. The chart shows a fake decline.
  - D) Scale up to a full month: rejected. Invents data, and December sales aren't evenly spread (pre-Christmas).
- Implementation:
  - Pipeline keeps all rows. Handling happens in the metrics layer.
  - All-time metrics (Top Products, Customer Revenue, Country) include Dec 2011.
  - Monthly Revenue: Dec 2011 excluded from the trend or clearly labeled partial.
  - Retention: Nov -> Dec 2011 pair excluded.
  - Dashboard "current" monthly value = latest COMPLETE month (Nov 2011).
  - Partial month is detected in code (latest date isn't month-end), not hard-coded, so it still works if the data is refreshed.

**D7a Data types**
- Rule: IDs and codes are TEXT even if they look numeric (no math is done on them). Only real quantities/amounts are numeric.
- invoice_no TEXT (contains "C"/"A" prefixes); stock_code TEXT (letters in codes); description TEXT (whitespace stripped)
- quantity INTEGER; unit_price REAL; customer_id INTEGER, nullable (fixes 17850.0 float problem); country TEXT
- invoice_date TEXT in ISO format (YYYY-MM-DD HH:MM:SS): SQLite has no date type; ISO sorts correctly and works with strftime. Rejected Unix timestamps (unreadable, need conversion in every query).
- Derived columns: revenue (quantity x unit_price), invoice_month (YYYY-MM), is_cancelled and is_product as 0/1 (SQLite has no boolean)
- Column names converted to snake_case (SQL convention, avoids quoting)
- Caveat: money stored as REAL can have tiny float rounding errors. Production systems often store pennies as integers. Fine for analytics; round to 2 decimals for display.
- To check in metrics: the same stock_code can have multiple descriptions, so Top Products should group by stock_code.
- customer_id TEXT (changed from INTEGER to follow my "IDs are text" rule). Converted to whole number first, then text, so it's stored as "17850", not "17850.0".
- Money as REAL (a float): floats can't represent some decimals exactly (0.1 + 0.2 = 0.30000000000000004). Fine for analytics; financial systems store whole pennies or use an exact DECIMAL type.
- SQLite has only 5 storage types (NULL, INTEGER, REAL, TEXT, BLOB): no native DATE, DECIMAL, or BOOLEAN, unlike MySQL/PostgreSQL. It accepts "DATE" in CREATE TABLE but stores it as text/number underneath. That's a trade-off of its single-file design and a reason to move to PostgreSQL or a warehouse at scale.

Online Retail.xlsx
      ↓  pipeline.py loads it
raw_transactions        (untouched copy)
      ↓  pipeline.py cleans it (D1–D7)
transactions            (cleaned, with flags + new columns)
      ↓  metrics_definitions.sql
product_sales           (view: is_product = 1)
customer_sales          (view: product_sales with a CustomerID)
      ↓
KPI views               (monthly revenue, retention, AOV, customer revenue, top products)
      ↓
Streamlit dashboard

**D7b Table and view design: raw layer + cleaned table + views**
- Structure: raw_transactions (untouched) -> transactions (cleaned, flags, derived columns) -> base views (product_sales, customer_sales) -> KPI views -> dashboard
- Table vs. view: tables store data; views are saved queries that always reflect the current table.
- Options considered:
  - A) One cleaned table + views: rejected. Simple, but no way to check what cleaning removed.
  - B) Star schema (fact + customer/product/date dimensions): deferred. Textbook design and would fix multiple-descriptions-per-product, but too much work for the timebox with only 8 columns.
  - C) Raw layer + cleaned table + views: chosen. Nearly as simple as A, and enables validation (raw count - cleaned count = rows dropped in D2/D3).
- Validation: pipeline prints a cleaning summary (rows loaded, dropped per step, remaining, revenue before/after).
- Refresh: pipeline.py runs metrics_definitions.sql at the end, so one command rebuilds everything.
- Next step with more time: star schema with dim_product (one description per stock_code) and dim_customer.

## Pipeline

**D8 Pipeline structure: load -> clean -> validate -> load to SQLite -> summary**
- Source file: loaded from data/Online Retail.xlsx (manually downloaded from UCI). Auto-download deferred; the script stops with download instructions if the file is missing.
- Only D2 and D3 remove rows; D1 and D4 add flags; D5 and D6 are intentionally handled downstream (drop-vs-flag principle).
- Validation runs BEFORE writing to the database; if any check fails, nothing is loaded, so bad data never reaches the dashboard.
- Re-runnable: tables are replaced (not appended) on every run, so running twice doesn't duplicate data.
- Cross-check: product row count (531,208) matches the separate exploration script.

**D8 results (first successful run)**
- All 5 validation checks passed.
- Rows: 541,909 loaded -> 539,394 after D2 -> 534,131 after D3
- Product rows: 531,208 (matches exploration script exactly)
- Cross-checks that matched exploration:
  - D2 removed 2,515 rows with £0 revenue change (confirms they were all £0)
  - D3 removed 5,263 rows (not 5,268: 5 duplicates were also zero-price, already removed by D2); revenue dropped £21,740.98, exactly the measured duplicate revenue
  - Cancellations: 9,251 = 9,288 - 37 duplicated cancellations
- Net product revenue: £9,771,318.16, higher than all-row cleaned revenue (£9,726,006.95) because non-product rows are net negative (mainly Amazon fees), as noted in D4.
- Flagged, not dropped: 2,923 non-product rows; 9,251 cancellations; 132,567 rows with no customer_id.

## Metrics layer

**M1 KPI view grain: month x country, storing additive building blocks**
- Grain = the level of detail a view keeps. A view with one row per month can't support a country filter (e.g., "Jan £100" can't be split back into UK £70 + France £30).
- Both options support the PDF's filters; the difference is where the metric logic lives.
- Options considered:
  - A) Month-only views; dashboard writes its own filtered queries: rejected. Each metric would be defined in two places and could silently drift apart.
  - B) Month x country views with additive columns: chosen. Dashboard reads the views directly, so each metric is defined once.
- Rule: store sums and counts, compute ratios AFTER filtering. You can't average averages.
  - Example: UK 100 orders/£1,000 (AOV £10), France 1 order/£1,000 (AOV £1,000). Average of AOVs = £505 (wrong); total £2,000 / 101 orders = £19.80 (right).
- Retention uses the same approach (store active and retained customer counts, divide after filtering).
- Edge case measured: 8 customers (of ~4,300) appear under more than one country, so they could be double-counted when countries are combined. Accepted and documented; fixing it would need a "home country" rule for very little benefit.
- Base views: product_sales (D4), customer_sales (D5). DROP VIEW IF EXISTS before each CREATE so the file can be re-run.

**D9 Known data-entry errors: drop 3 mistaken-order/correction pairs (6 invoices) via an explicit list**
- Found by: scanning product rows with |revenue| > £20,000 after building KPI 1 (Jan and Dec 2011 had unusually large cancellations).
- The three pairs:
  - Jan 2011, customer 12346: 74,215 storage jars (£77,183.60), cancelled 16 min later (541431 / C541433)
  - Dec 2011, customer 16446: 80,995 paper craft birdies (£168,469.60), cancelled 12 min later (581483 / C581484)
  - Jun 2011, customer 15098: picnic set entered as 60 x £649.50 = £38,970 (556444); refund entered under code M (C556445), then re-entered correctly as 1 x £649.50
- Why it mattered:
  - Jan/Dec pairs net to £0, but inflate gross revenue, distort AOV (fake huge orders) and Top Products.
  - The picnic refund was coded as Manual, so D4 excluded it while keeping the mistaken sale: product revenue was overstated by £38,970.
- Options considered:
  - A) Accept and document: rejected. Knowingly overstates revenue.
  - B) Drop the pairs via explicit list: chosen. Precise, fixes all affected metrics, consistent with drop-vs-flag.
  - C) Treat all Manual cancellations as product refunds: deferred. Unknown what each Manual refund was for; could under-count.
- Lesson: D4's assumption that all M rows are adjustments was incomplete; some are refunds of product sales.
- Caveat: list only covers errors found with the £20K threshold; smaller ones may remain.
- Next step: a general rule matching sales to cancellations (same customer, product, opposite quantity, within minutes).
- Result: removed 6 rows (1 per invoice). All-row revenue unchanged (pairs net to £0); net product revenue dropped by exactly £38,970 to £9,732,348.16, so only the overstatement changed.
- Note: D8 first-run numbers (531,208 product rows, £9,771,318.16) are from before D9. Current: 531,203 product rows, £9,732,348.16.

**M2 Retention definition: month-over-month (Option A)**
- Options considered:
  - A) Month-over-month (% of a month's customers who buy again next month): chosen. Fits the PDF's definition AND gives one value per month for the required time-series chart.
  - B) One overall % of customers with any consecutive-month purchases: rejected. No monthly chart.
  - C) Cohort retention by first purchase month: deferred. Richer, but complex and not one line on a chart.
- "Purchase" = non-cancelled product order; a month with only returns doesn't count.
- "Retained" = bought again in any country (so multi-country customers aren't penalized).
- Reuses KPI 1's is_partial_month flag, so the D6 logic is written once.
- Results: 11 months (Dec 2010 - Oct 2011), retention 30.9% - 45.3%. Latest (Oct 2011) = 45.3%. Higher in the second half of the year, consistent with pre-Christmas buying.

**M3 AOV: net revenue / non-cancelled orders**
- Rejected gross / orders (overstates, ignores returns) and net / all invoices (counts returns as orders).
- Reuses KPI 1's net_revenue so revenue is defined once.
- No partial-month exclusion needed: averages aren't distorted by a short month.
- Result: £492.28 across 19,770 orders (= £9,732,348 / 19,770, matches KPI 1).

**M4 Observed Customer Revenue: net per customer; show average AND median; keep negatives**
- 4,361 customers; average £1,886.38, median £642.77. Average is ~3x median (skewed by big buyers), so the median is shown too.
- 30 customers have negative totals; kept rather than floored or hidden.
- Cross-check: 4,361 x £1,886 ≈ £8.23M = total revenue minus ~£1.5M guest revenue.
- Named "observed," not CLV: one-year window, no prediction.

**M5 Top Products: net revenue, grouped by stock_code, ranked after filtering**
- Net (not gross) so cancelled orders can't inflate rankings (confirmed: D9's mistaken order is not in the top 10).
- 217 codes have multiple descriptions; MAX() picks a display name. Affects names only, not revenue.
- Next step: a product dimension table using the most common description per code.

## Dashboard

**D10 Dashboard: Streamlit, reads KPI views only; exported as PDF**
- All metric logic stays in metrics_definitions.sql; the dashboard only filters, sums, then divides (M1).
- Filters: month range slider + country multi-select (2 interactive filters required by the PDF).
- KPI cards: Monthly Revenue = latest COMPLETE month with change vs. prior month (D6); Retention = latest available month; AOV and customer revenue over the selection; median shown alongside average (M4).
- Partial Dec 2011 shown in grey on the revenue chart.
- Verified: unfiltered values match the SQL checks exactly (£9,732,348; 45.3%; £492.28; 19,770 orders; £643 median; 4,361 customers).
- Bug found while testing filters: months appeared out of order in filtered charts (Altair's sort=None is unreliable). Fixed by passing an explicit sort order.
- Deferred: deploying to Streamlit Community Cloud for a public link; PDF export meets the requirement.