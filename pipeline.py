"""
pipeline.py

Loads the UCI Online Retail dataset, cleans it, and loads it into SQLite.
Every cleaning rule is tagged with its decision number (D1-D7).
See decision_log.md for the reasoning behind each one.

Run:  python pipeline.py
"""

import sqlite3
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------
# Settings
# ---------------------------------------------------------------
SOURCE_FILE = Path("data/Online Retail.xlsx")
DB_FILE = Path("retail.db")
METRICS_SQL = Path("metrics_definitions.sql")

# D4: explicit list of non-product codes (a pattern rule would drop real products)
NON_PRODUCT_CODES = [
    "POST", "DOT", "C2",                  # shipping charged to customers
    "AMAZONFEE", "BANK CHARGES", "CRUK",  # fees (business costs)
    "M", "m", "B", "D", "S",              # manual adjustments, bad debt, discounts, samples
]
GIFT_VOUCHER_PREFIX = "gift_0001"         # gift vouchers (not earned until redeemed)

# D9: known data-entry errors (mistaken order + its correction), found by scanning for rows > £20K
KNOWN_ERROR_INVOICES = [
    "541431", "C541433",   # Jan 2011: 74,215 storage jars ordered, cancelled 16 min later
    "556444", "C556445",   # Jun 2011: picnic set entered as 60 x £649.50; refund coded as Manual (M)
    "581483", "C581484",   # Dec 2011: 80,995 paper craft birdies ordered, cancelled 12 min later
]

# D7a: declared SQLite types for the cleaned table
COLUMN_TYPES = {
    "invoice_no": "TEXT",
    "stock_code": "TEXT",
    "description": "TEXT",
    "quantity": "INTEGER",
    "invoice_date": "TEXT",
    "invoice_month": "TEXT",
    "unit_price": "REAL",
    "revenue": "REAL",
    "customer_id": "TEXT",
    "country": "TEXT",
    "is_cancelled": "INTEGER",
    "is_product": "INTEGER",
}


# ---------------------------------------------------------------
# 1. Load
# ---------------------------------------------------------------
def load_raw():
    if not SOURCE_FILE.exists():
        raise FileNotFoundError(
            f"{SOURCE_FILE} not found. Download it from "
            "https://archive.ics.uci.edu/dataset/352/online+retail "
            "and put 'Online Retail.xlsx' in the data/ folder."
        )
    print(f"Loading {SOURCE_FILE} (this takes about a minute)...")
    return pd.read_excel(SOURCE_FILE)


# ---------------------------------------------------------------
# 2. Clean
# ---------------------------------------------------------------
def clean(raw):
    summary = []

    def record(step, frame):
        revenue = (frame["Quantity"] * frame["UnitPrice"]).sum()
        summary.append((step, len(frame), revenue))

    df = raw.copy()
    record("Loaded raw data", df)

    # D2: drop zero-price rows (warehouse adjustments; they add no revenue)
    df = df[df["UnitPrice"] != 0]
    record("D2: dropped zero-price rows", df)

    # D3: drop exact duplicates, keeping one copy
    df = df.drop_duplicates()
    record("D3: dropped exact duplicates", df)

    # D9: drop known data-entry error pairs
    df = df[~df["InvoiceNo"].astype(str).isin(KNOWN_ERROR_INVOICES)]
    record("D9: dropped known error invoices", df)

    # D7a: snake_case column names
    df = df.rename(columns={
        "InvoiceNo": "invoice_no",
        "StockCode": "stock_code",
        "Description": "description",
        "Quantity": "quantity",
        "InvoiceDate": "invoice_date",
        "UnitPrice": "unit_price",
        "CustomerID": "customer_id",
        "Country": "country",
    })

    # D7a: data types (IDs and codes are text; quantities and amounts are numbers)
    df["invoice_no"] = df["invoice_no"].astype(str)
    df["stock_code"] = df["stock_code"].astype(str)
    df["description"] = df["description"].astype("string").str.strip()
    df["quantity"] = df["quantity"].astype(int)
    df["unit_price"] = df["unit_price"].astype(float)
    df["customer_id"] = df["customer_id"].astype("Int64").astype("string")  # 17850.0 -> 17850 -> "17850"
    df["country"] = df["country"].astype(str)

    # Derived columns
    df["revenue"] = df["quantity"] * df["unit_price"]
    df["invoice_month"] = df["invoice_date"].dt.strftime("%Y-%m")
    df["invoice_date"] = df["invoice_date"].dt.strftime("%Y-%m-%d %H:%M:%S")

    # D1: flag cancellations (kept so net revenue subtracts them)
    df["is_cancelled"] = df["invoice_no"].str.startswith("C").astype(int)

    # D4: flag non-product rows (kept in the table, excluded by the product_sales view)
    non_product = (
        df["stock_code"].isin(NON_PRODUCT_CODES)
        | df["stock_code"].str.startswith(GIFT_VOUCHER_PREFIX)
    )
    df["is_product"] = (~non_product).astype(int)

    # D5: rows with no customer_id are kept on purpose (handled by the customer_sales view)
    # D6: the partial Dec 2011 month is handled in the metrics layer, not here

    df = df[list(COLUMN_TYPES.keys())].reset_index(drop=True)
    return df, summary


# ---------------------------------------------------------------
# 3. Validate
# ---------------------------------------------------------------
def validate(df):
    checks = {
        "No zero-price rows remain": (df["unit_price"] == 0).sum() == 0,
        "No exact duplicate rows remain": df.duplicated().sum() == 0,
        "Every negative quantity is a cancellation":
            ((df["quantity"] < 0) & (df["is_cancelled"] == 0)).sum() == 0,
        "Customer IDs have no '.0'":
            not df["customer_id"].dropna().str.endswith(".0").any(),
        "Every row has an invoice date": df["invoice_date"].notna().all(),
        "No known error invoices remain":
            not df["invoice_no"].isin(KNOWN_ERROR_INVOICES).any(),
    }

    print("\nValidation checks")
    for name, passed in checks.items():
        print(f"  {'PASS' if passed else 'FAIL'}  {name}")

    if not all(checks.values()):
        raise ValueError("Validation failed. Not loading data into the database.")


# ---------------------------------------------------------------
# 4. Load into SQLite
# ---------------------------------------------------------------
def load_to_sqlite(raw, df):
    conn = sqlite3.connect(DB_FILE)
    try:
        # D7b: raw layer (untouched copy) + cleaned table
        raw.to_sql("raw_transactions", conn, if_exists="replace", index=False)
        df.to_sql("transactions", conn, if_exists="replace", index=False,
                  dtype=COLUMN_TYPES)

        # D7b: rebuild all views so one command refreshes everything
        if METRICS_SQL.exists():
            conn.executescript(METRICS_SQL.read_text())
            print(f"\nRan {METRICS_SQL} (views rebuilt)")
        else:
            print(f"\n{METRICS_SQL} not found yet. Skipping views.")

        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------
# 5. Summary
# ---------------------------------------------------------------
def print_summary(summary, df):
    print("\nCleaning summary")
    print(f"  {'Step':<32}{'Rows':>10}{'Revenue (£)':>16}")
    for step, rows, revenue in summary:
        print(f"  {step:<32}{rows:>10,}{revenue:>16,.2f}")

    products = df[df["is_product"] == 1]
    print("\nIn the cleaned table")
    print(f"  Product rows (is_product = 1):  {len(products):,}")
    print(f"  Non-product rows (flagged):     {(df['is_product'] == 0).sum():,}")
    print(f"  Cancellation rows (flagged):    {df['is_cancelled'].sum():,}")
    print(f"  Rows with no customer_id:       {df['customer_id'].isna().sum():,}")
    print(f"  Net product revenue:            £{products['revenue'].sum():,.2f}")


# ---------------------------------------------------------------
# Run
# ---------------------------------------------------------------
def main():
    raw = load_raw()
    df, summary = clean(raw)
    validate(df)
    load_to_sqlite(raw, df)
    print_summary(summary, df)
    print(f"\nDone. Database written to {DB_FILE}")


if __name__ == "__main__":
    main()