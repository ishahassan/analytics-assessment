import pandas as pd

pd.set_option("display.max_columns", None)
pd.set_option("display.width", 200)

import os

if os.path.exists("data/raw.pkl"):
    df = pd.read_pickle("data/raw.pkl")
else:
    df = pd.read_excel("data/Online Retail.xlsx")
    df.to_pickle("data/raw.pkl")

# print("Date range:", df["InvoiceDate"].min(), "to", df["InvoiceDate"].max())

# cancelled = df["InvoiceNo"].astype(str).str.startswith("C")
# print("\nCancellation rows (InvoiceNo starts with C):", cancelled.sum())

# print("Rows with Quantity <= 0:", (df["Quantity"] <= 0).sum())
# print("Rows with UnitPrice <= 0:", (df["UnitPrice"] <= 0).sum())
# print("Exact duplicate rows:", df.duplicated().sum())

# print("\nNegative-quantity rows that are NOT cancellations:")
# print(df[(df["Quantity"] <= 0) & ~cancelled].head(5))

# print("\nStock codes that are all letters (possible non-products):")
# letters = df["StockCode"].astype(str).str.fullmatch(r"[A-Za-z ]+")
# print(df.loc[letters, ["StockCode", "Description"]].drop_duplicates())

# print("\nSample of rows with missing Description:")
# print(df[df["Description"].isna()].head(5))

# print("\n--- Decision 2 checks ---")
# zero_price = df["UnitPrice"] == 0
# print("Rows with UnitPrice == 0:", zero_price.sum())
# print("  ...of those, with a CustomerID:", df.loc[zero_price, "CustomerID"].notna().sum())
# print("\nRows with UnitPrice < 0:")
# print(df[df["UnitPrice"] < 0])

# neg_not_cancel = (df["Quantity"] < 0) & ~df["InvoiceNo"].astype(str).str.startswith("C")
# print("\nNon-cancellation negatives with UnitPrice != 0:", (neg_not_cancel & ~zero_price).sum())

# print("\n--- Decision 3 checks ---")
# dups = df.duplicated()
# revenue = df["Quantity"] * df["UnitPrice"]
# print("Duplicate rows:", dups.sum())
# print("Revenue in duplicate rows:", round(revenue[dups].sum(), 2))
# print("Total revenue (all rows):", round(revenue.sum(), 2))
# print("Share of revenue:", round(revenue[dups].sum() / revenue.sum() * 100, 2), "%")
# print("Duplicates that are cancellations:", df.loc[dups, "InvoiceNo"].astype(str).str.startswith("C").sum())

# print("\n--- Decision 4 checks ---")
# code = df["StockCode"].astype(str)
# standard = code.str.fullmatch(r"\d{5}[A-Za-z]{0,2}")
# odd = df[~standard].copy()
# odd["revenue"] = odd["Quantity"] * odd["UnitPrice"]
# summary = odd.groupby("StockCode").agg(
#     rows=("revenue", "size"),
#     revenue=("revenue", "sum"),
#     description=("Description", "first"),
# ).sort_values("revenue")
# print(summary.to_string())

# print("\nInvoices starting with 'A':")
# print(df[df["InvoiceNo"].astype(str).str.startswith("A")])

print("\n--- Decision 5 checks ---")
non_product = ["POST", "DOT", "C2", "AMAZONFEE", "BANK CHARGES", "CRUK",
               "M", "m", "B", "D", "S"]
code = df["StockCode"].astype(str)

clean = df[df["UnitPrice"] != 0].drop_duplicates()
code = clean["StockCode"].astype(str)
clean = clean[~code.isin(non_product) & ~code.str.startswith("gift_0001")]

revenue = clean["Quantity"] * clean["UnitPrice"]
missing = clean["CustomerID"].isna()

print("Rows after D2-D4:", len(clean))
print("Rows with no CustomerID:", missing.sum(), f"({missing.mean() * 100:.1f}%)")
print("Revenue with no CustomerID:", round(revenue[missing].sum(), 2))
print("Share of revenue:", round(revenue[missing].sum() / revenue.sum() * 100, 1), "%")