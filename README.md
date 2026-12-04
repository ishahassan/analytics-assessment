# Online Retail Analytics: Analytics Engineering Co-op Assessment

End-to-end analytics on the UCI Online Retail dataset (UK online retailer, Dec 2010 - Dec 2011): a Python pipeline that cleans, validates, and loads the data into SQLite, a SQL metrics layer with 5 documented KPIs, and a Streamlit dashboard.

**Time spent:** 3 hours 15 minutes (timebox: 3-4 hours)

## What works

- `pipeline.py` loads, cleans, validates, and loads the data into SQLite, then rebuilds all metric views. One command refreshes everything.
- `metrics_definitions.sql` defines all 5 KPIs as SQL views at month x country grain, so dashboard filters work without re-defining any metric.
- `metrics_documentation.md` documents each KPI: business definition, SQL logic, refresh, and caveats.
- `dashboard.py` is a single-page Streamlit dashboard with all 5 KPIs, time-series charts for revenue and retention, top 10 products, revenue by country, and month-range and country filters. Exported as `dashboard.pdf`.
- `decision_log.md` records every cleaning and modeling decision, the options considered, and the evidence behind each.

Every number on the dashboard was cross-checked against independent SQL queries (e.g., total net product revenue of £9,732,348 matches across the pipeline, the monthly revenue view, and the dashboard).

## Setup

Requires Python 3.10+.

**1.** Clone this repo and open a terminal in the project folder.

**2.** Create and activate a virtual environment.

Mac/Linux:

```bash
python3 -m venv venv
source venv/bin/activate
```

Windows (PowerShell):

```powershell
python -m venv venv
venv\Scripts\activate
```

**3.** Install dependencies:

```bash
pip install -r requirements.txt
```

**4.** Download the dataset from https://archive.ics.uci.edu/dataset/352/online+retail, unzip it, and put `Online Retail.xlsx` in the `data/` folder.

**5.** Run the pipeline (about a minute, mostly reading the Excel file):

```bash
python pipeline.py
```

**6.** Launch the dashboard:

```bash
streamlit run dashboard.py
```

## How to refresh

Run `python pipeline.py`. 

It rebuilds the raw table, the cleaned table, and every view in `metrics_definitions.sql`, replacing (not appending) each time, so it is safe to re-run. Then refresh the dashboard in the browser.

If any validation check fails, the pipeline stops before writing to the database, so bad data never reaches the dashboard.
## Architecture

Data flows through four layers, each built from the one above it:

```
Online Retail.xlsx
      ↓  pipeline.py: load
raw_transactions
      ↓  pipeline.py: clean + validate
transactions
      ↓  metrics_definitions.sql
product_sales, customer_sales   (base views)
      ↓
kpi_* views                     (5 KPIs)
      ↓
dashboard.py
```

| Layer | Name | What it holds |
|---|---|---|
| Raw | `raw_transactions` | Untouched copy of the source, kept for validation and audit |
| Cleaned | `transactions` | Cleaned rows with proper types and flags (`is_cancelled`, `is_product`). Only D2, D3, and D9 remove rows; D1 and D4 add flags |
| Base views | `product_sales` | Product rows only (D4) |
| | `customer_sales` | Product rows with a known customer (D5) |
| KPI views | `kpi_monthly_revenue` | Month x country: gross, cancellations, net, partial-month flag |
| | `kpi_customer_retention` | Month x country: active and retained customer counts |
| | `kpi_aov` | Month x country: net revenue and order counts |
| | `kpi_customer_revenue` | Customer x month x country: net revenue |
| | `kpi_product_revenue` | Product x month x country: net revenue and quantity |
| | `kpi_top_products_all_time` | All-time product ranking |
| Dashboard | `dashboard.py` | Filters, sums, then divides. No metric logic lives here |

**Stack:** Python + pandas for loading and cleaning, SQLite for storage and the
metrics layer, Streamlit + Altair for the dashboard. I chose SQLite and Streamlit
because I already knew them, which let me spend the timebox on data correctness
rather than learning new tools. SQLite's trade-offs (no native date, decimal, or
boolean types; slower analytics at scale) are fine at ~540K rows. At scale I'd move
to DuckDB, PostgreSQL, or a warehouse like BigQuery.

## Data model decisions and trade-offs

Full reasoning, options considered, and evidence for each decision are in
`decision_log.md`. Summary:

| Decision | Choice | Why |
|---|---|---|
| D1 Cancellations | Keep, flag, subtract | Assignment asks for net revenue; nothing hidden |
| D2 Zero-price rows | Drop (2,515 rows) | Warehouse adjustments; £0 revenue by definition |
| D3 Exact duplicates | Drop (5,263 rows) | 0.22% of revenue; dropping can't overstate revenue |
| D4 Non-product codes | Flag; exclude from revenue | Fees (e.g., -£221K Amazon fees) are costs, not sales |
| D5 Missing CustomerID | Keep; exclude only from customer metrics | Dropping would remove £1.5M (15%) of real sales |
| D6 Partial Dec 2011 | Keep; flag in monthly metrics | Totals stay accurate; trends don't show a fake drop |
| D7 Types and layers | IDs as text; raw + cleaned + views | Enables validation; each filter lives in one place |
| D9 Known data errors | Drop 3 order/correction pairs | One mistaken sale overstated revenue by £38,970 |
| M1 View grain | Month x country, additive columns | Filters work and each metric is defined once |

Two principles guided these choices:

- **Drop vs. flag:** drop rows no metric should use; flag rows some metrics need. Each filter lives in one view, so no query can forget it.
- **When uncertain, don't overstate revenue.** Definitional questions (like whether fees count as revenue) are decided by what's correct, then documented.

**Known data quirks noted but not fixed:**

- 217 stock codes have multiple descriptions. This affects display names only; revenue is grouped by code.
- "Unspecified" and "European Community" appear as countries (~£5.9K combined).
- 8 customers appear under more than one country, so they may be double-counted when countries are combined.
- Small filtered groups (e.g., one country's retention) are noisy because they're based on few customers.

## Time spent by task

| Task | Approx. time |
|---|---|
| Setup and data exploration | 35mins |
| Cleaning decisions + pipeline.py | 50mins |
| Metrics layer (5 KPIs) + documentation | 45mins |
| Dashboard + PDF export | 30mins |
| README and repo | 35mins |
| **Total** | **~3hrs 15mins** |

## Priorities and what I deferred

I prioritized correctness of the numbers over breadth: exploring the data before writing any cleaning code, measuring the impact of each edge case before deciding,and cross-checking every metric against an independent query. That's why most of the time went to the pipeline and metrics layer, and the dashboard uses default styling.

| Deferred | Why |
|---|---|
| Matching cancellations to their original orders | No field links them; matching would be guesswork within the timebox |
| Star schema (product, customer, date dimensions) | The most valuable next modeling step, but not needed for 5 KPIs on 8 columns |
| Cohort retention | Richer than month-over-month, but doesn't fit one monthly chart |
| Public dashboard link (Streamlit Cloud) | The PDF meets the requirement; it's static, so filters and tooltips need the local app |
| Automated tests and orchestration (dbt, Airflow) | Validation checks in the pipeline cover the current scope |
| Auto-downloading the source file | A manual download with a clear error message was enough for now |

## What I'd do next

1. **General cancellation matching:** match each cancellation to its original sale (same customer, product, and opposite quantity, within a short time window). This would replace the hand-made D9 list and catch errors smaller than the £20K scan threshold.
2. **Product and customer dimensions:** a product table with one canonical description per stock code (the most common one), and a customer table with a single home country.
3. **Deploy the dashboard** to Streamlit Community Cloud for a public, interactive link.
4. **Move the metrics layer to dbt** with tests (unique keys, not-null columns, accepted values), so validation runs automatically on every build.
5. **Extend the analysis:** compare guest vs. known-customer orders, and add a shipping revenue metric (currently excluded from product revenue).

## How I used AI tools

I used Claude as a collaborator throughout the project. I started by using it to understand the project requirements and plan my approach. For each decision, it explained my options and their trade-offs, and it drafted the code and SQL. I verified its suggestions, pushed back when something didn't make sense, and made each decision myself, running every script and check and keeping a decision log as I went.

For example, I pushed back when it suggested storing customer IDs as integers, since I'd set a rule that IDs should be treated consistently as text. I also set the principle that when the data was uncertain, I'd rather under-report revenue than overstate it, which guided several cleaning decisions. I used it for debugging and formatting while building the dashboard. I made sure I understood every line, asked
follow-up questions, and approved each piece before using it or moving on.

## Repository structure

```
analytics-assessment/
├── README.md                   start here
├── pipeline.py                 load, clean, validate, load to SQLite, rebuild views
├── metrics_definitions.sql     base views + 5 KPI views
├── metrics_documentation.md    definition, logic, refresh, caveats for each KPI
├── decision_log.md             every decision, options considered, and evidence
├── dashboard.py                Streamlit dashboard
├── dashboard.pdf               dashboard export
├── requirements.txt            Python dependencies
├── exploration/                scripts used to investigate the data before cleaning
│   ├── explore.py
│   └── check.py
└── data/                       put Online Retail.xlsx here (not committed)
```

`retail.db` is created by `pipeline.py` and isn't committed; run the pipeline to build it.