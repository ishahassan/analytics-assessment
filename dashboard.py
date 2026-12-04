"""
dashboard.py

Single-page Streamlit dashboard for the Online Retail KPIs.
Reads the KPI views built by pipeline.py + metrics_definitions.sql.
All ratios (AOV, retention %) are computed AFTER filtering (decision M1).

Run:  streamlit run dashboard.py
"""

import sqlite3
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DB_FILE = Path("retail.db")

st.set_page_config(page_title="Online Retail KPI Dashboard", layout="wide")


# ---------------------------------------------------------------
# Load the KPI views
# ---------------------------------------------------------------
@st.cache_data
def load_view(view_name):
    conn = sqlite3.connect(DB_FILE)
    try:
        return pd.read_sql(f"SELECT * FROM {view_name}", conn)
    finally:
        conn.close()


if not DB_FILE.exists():
    st.error("retail.db not found. Run `python pipeline.py` first.")
    st.stop()

revenue = load_view("kpi_monthly_revenue")
retention = load_view("kpi_customer_retention")
aov = load_view("kpi_aov")
customers = load_view("kpi_customer_revenue")
products = load_view("kpi_product_revenue")


# ---------------------------------------------------------------
# Filters (sidebar)
# ---------------------------------------------------------------
st.sidebar.header("Filters")
months = sorted(revenue["invoice_month"].unique())
start_month, end_month = st.sidebar.select_slider(
    "Month range", options=months, value=(months[0], months[-1])
)
countries = sorted(revenue["country"].unique())
selected_countries = st.sidebar.multiselect("Countries (leave empty for all)", countries)


def apply_filters(df):
    out = df[(df["invoice_month"] >= start_month) & (df["invoice_month"] <= end_month)]
    if selected_countries:
        out = out[out["country"].isin(selected_countries)]
    return out


rev_f = apply_filters(revenue)
if rev_f.empty:
    st.warning("No data for these filters.")
    st.stop()
ret_f = apply_filters(retention)
aov_f = apply_filters(aov)
cust_f = apply_filters(customers)
prod_f = apply_filters(products)


# ---------------------------------------------------------------
# Calculations (sum first, divide after: M1)
# ---------------------------------------------------------------
monthly = rev_f.groupby("invoice_month", as_index=False).agg(
    gross=("gross_revenue", "sum"),
    cancellations=("cancellations", "sum"),
    net=("net_revenue", "sum"),
    partial=("is_partial_month", "max"),
)
monthly["label"] = monthly["invoice_month"] + monthly["partial"].map({1: " (partial)", 0: ""})
complete_months = monthly[monthly["partial"] == 0]

ret_monthly = ret_f.groupby("invoice_month", as_index=False)[
    ["active_customers", "retained_customers"]
].sum()
ret_monthly["retention_pct"] = 100 * ret_monthly["retained_customers"] / ret_monthly["active_customers"]

total_net = aov_f["net_revenue"].sum()
total_orders = aov_f["order_count"].sum()

cust_totals = cust_f.groupby("customer_id")["net_revenue"].sum()

top10 = (
    prod_f.groupby(["stock_code", "description"], as_index=False, dropna=False)["net_revenue"]
    .sum()
    .nlargest(10, "net_revenue")
)

by_country = rev_f.groupby("country", as_index=False)["net_revenue"].sum().merge(
    aov_f.groupby("country", as_index=False)["order_count"].sum(), on="country"
)
by_country["share_pct"] = 100 * by_country["net_revenue"] / by_country["net_revenue"].sum()
by_country["aov"] = by_country["net_revenue"] / by_country["order_count"].where(by_country["order_count"] > 0)
by_country = by_country.sort_values("net_revenue", ascending=False)


# ---------------------------------------------------------------
# Header + KPI cards
# ---------------------------------------------------------------
st.title("Online Retail KPI Dashboard")
country_text = ", ".join(selected_countries) if selected_countries else "All countries"
st.caption(f"{start_month} to {end_month} · {country_text}")

c1, c2, c3 = st.columns(3)
c4, c5, c6 = st.columns(3)

with c1:
    if not complete_months.empty:
        latest = complete_months.iloc[-1]
        delta = None
        if len(complete_months) > 1:
            prev = complete_months.iloc[-2]["net"]
            if prev:
                delta = f"{100 * (latest['net'] - prev) / prev:+.1f}% vs prior month"
        st.metric(f"Monthly Revenue ({latest['invoice_month']})", f"£{latest['net']:,.0f}", delta)
        st.caption("Latest complete month")
    else:
        st.metric("Monthly Revenue", "n/a")
        st.caption("Only a partial month selected")

with c2:
    if not ret_monthly.empty:
        last = ret_monthly.iloc[-1]
        st.metric(f"Retention ({last['invoice_month']} → next)", f"{last['retention_pct']:.1f}%")
        st.caption("Bought again the following month")
    else:
        st.metric("Retention", "n/a")
        st.caption("Needs a month followed by a complete month")

with c3:
    st.metric("Average Order Value", f"£{total_net / total_orders:,.2f}" if total_orders else "n/a")
    st.caption(f"{total_orders:,} orders")

with c4:
    if not cust_totals.empty:
        st.metric("Median Revenue per Customer", f"£{cust_totals.median():,.0f}")
        st.caption(f"Average £{cust_totals.mean():,.0f} · {len(cust_totals):,} known customers")
    else:
        st.metric("Median Revenue per Customer", "n/a")

with c5:
    if not top10.empty:
        st.metric("Top Product (net revenue)", f"£{top10.iloc[0]['net_revenue']:,.0f}")
        st.caption(str(top10.iloc[0]["description"]))

with c6:
    st.metric("Net Revenue (selection)", f"£{total_net:,.0f}")
    st.caption("All months in the selected range")

# ---------------------------------------------------------------
# Time series: Monthly Revenue + Retention
# ---------------------------------------------------------------
left, right = st.columns(2)

with left:
    st.subheader("Monthly Net Revenue")
    revenue_chart = alt.Chart(monthly).mark_bar().encode(
        x=alt.X("label:N", sort=list(monthly["label"]), title="Month"),
        y=alt.Y("net:Q", title="Net revenue (£)"),
        color=alt.condition(alt.datum.partial == 1, alt.value("#b0b0b0"), alt.value("#2b6cb0")),
        tooltip=[
            alt.Tooltip("label:N", title="Month"),
            alt.Tooltip("gross:Q", title="Gross (£)", format=",.0f"),
            alt.Tooltip("cancellations:Q", title="Cancellations (£)", format=",.0f"),
            alt.Tooltip("net:Q", title="Net (£)", format=",.0f"),
        ],
    )
    st.altair_chart(revenue_chart)
    st.caption("Grey = partial month (data ends 2011-12-09). Hover for gross vs. cancellations.")

with right:
    st.subheader("Monthly Customer Retention")
    if not ret_monthly.empty:
        retention_chart = alt.Chart(ret_monthly).mark_line(point=True).encode(
            x=alt.X("invoice_month:N", sort=list(ret_monthly["invoice_month"]), title="Starting month"),
            y=alt.Y("retention_pct:Q", title="Retention (%)"),
            tooltip=[
                alt.Tooltip("invoice_month:N", title="Month"),
                alt.Tooltip("active_customers:Q", title="Active customers"),
                alt.Tooltip("retained_customers:Q", title="Retained next month"),
                alt.Tooltip("retention_pct:Q", title="Retention %", format=".1f"),
            ],
        )
        st.altair_chart(retention_chart)
    st.caption("% of a month's known customers who bought again the next month. Ends Oct 2011 (Dec 2011 is partial).")


# ---------------------------------------------------------------
# Top products + Country breakdown
# ---------------------------------------------------------------
left, right = st.columns(2)

with left:
    st.subheader("Top 10 Products by Net Revenue")
    product_chart = alt.Chart(top10).mark_bar().encode(
        x=alt.X("net_revenue:Q", title="Net revenue (£)"),
        y=alt.Y("description:N", sort="-x", title=None, axis=alt.Axis(labelLimit=300)),
        tooltip=[
            alt.Tooltip("stock_code:N", title="Stock code"),
            alt.Tooltip("description:N", title="Product"),
            alt.Tooltip("net_revenue:Q", title="Net revenue (£)", format=",.0f"),
        ],
    )
    st.altair_chart(product_chart)

with right:
    st.subheader("Revenue by Country")
    table = by_country.rename(columns={
        "country": "Country",
        "net_revenue": "Net revenue (£)",
        "order_count": "Orders",
        "share_pct": "Share (%)",
        "aov": "AOV (£)",
    })
    st.dataframe(
        table.style.format({
            "Net revenue (£)": "£{:,.0f}",
            "Orders": "{:,}",
            "Share (%)": "{:.1f}%",
            "AOV (£)": "£{:,.2f}",
        }),
        hide_index=True, 
        column_order=["Country", "Net revenue (£)", "Orders", "Share (%)", "AOV (£)"],
        height=(len(table) + 1) * 35 + 3,
    )


# ---------------------------------------------------------------
# Notes
# ---------------------------------------------------------------
with st.expander("Definitions and caveats", expanded=True):
    st.markdown(
        "- **Revenue** is net product revenue: cancellations subtract; shipping, fees, and "
        "manual adjustments are excluded.\n"
        "- **Retention** and **customer revenue** cover known customers only (~85% of revenue).\n"
        "- **December 2011 is partial** (data ends 2011-12-09); the Monthly Revenue card shows the latest complete month.\n"
        "- Three large data-entry errors were removed. See `decision_log.md` and `metrics_documentation.md`."
    )