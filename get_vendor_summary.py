import pandas as pd
import sqlite3
import numpy as np
import logging
from ingestion_db import ingest_db   # keep this if you already have this helper

# --------------------------------------------------------
# Logging configuration
# --------------------------------------------------------
logging.basicConfig(
    filename="logs/get_vendor_summary.log",
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - %(message)s",
    filemode="a"
)

# --------------------------------------------------------
# Create Vendor Summary
# --------------------------------------------------------
def create_vendor_summary(conn):
    """
    Merge different tables to get the overall vendor summary
    and return as DataFrame.
    """
    query = """
    WITH FreightSummary AS (
        SELECT
            VendorNumber,
            SUM(Freight) AS FreightCost
        FROM vendor_invoice
        GROUP BY VendorNumber
    ),

    PurchaseSummary AS (
        SELECT
            p.VendorNumber,
            p.VendorName,
            p.Brand,
            p.Description,
            p.PurchasePrice,
            pp.Price AS ActualPrice,
            pp.Volume,
            SUM(p.Quantity) AS TotalPurchaseQuantity,
            SUM(p.Dollars) AS TotalPurchaseDollars
        FROM purchases p
        JOIN purchase_prices pp
            ON p.Brand = pp.Brand
        WHERE p.PurchasePrice > 0
        GROUP BY p.VendorNumber, p.VendorName, p.Brand, p.Description,
                 p.PurchasePrice, pp.Price, pp.Volume
    ),

    SalesSummary AS (
        SELECT
            VendorNo,
            Brand,
            SUM(SalesQuantity) AS TotalSalesQuantity,
            SUM(SalesDollars) AS TotalSalesDollars,
            SUM(SalesPrice) AS TotalSalesPrice,
            SUM(ExciseTax) AS TotalExciseTax
        FROM sales
        GROUP BY VendorNo, Brand
    )

    SELECT
        ps.VendorNumber,
        ps.VendorName,
        ps.Brand,
        ps.Description,
        ps.PurchasePrice,
        ps.ActualPrice,
        ps.Volume,
        ps.TotalPurchaseQuantity,
        ps.TotalPurchaseDollars,
        ss.TotalSalesQuantity,
        ss.TotalSalesDollars,
        ss.TotalSalesPrice,
        ss.TotalExciseTax,
        fs.FreightCost
    FROM PurchaseSummary ps
    LEFT JOIN SalesSummary ss
        ON ps.VendorNumber = ss.VendorNo
        AND ps.Brand = ss.Brand
    LEFT JOIN FreightSummary fs
        ON ps.VendorNumber = fs.VendorNumber
    ORDER BY ps.TotalPurchaseDollars DESC;
    """
    return pd.read_sql_query(query, conn)

# --------------------------------------------------------
# Clean and enrich data
# --------------------------------------------------------
def clean_data(df):
    """
    Clean the vendor summary DataFrame and add calculated columns.
    """
    # Ensure Volume is float
    if "Volume" in df.columns:
        df["Volume"] = df["Volume"].astype(float)

    # Fill NaN with 0
    df.fillna(0, inplace=True)

    # Strip leading/trailing spaces in string columns
    for col in ["VendorName", "Description"]:
        if col in df.columns and df[col].dtype == object:
            df[col] = df[col].str.strip()

    # Derived columns (safe division)
    df["GrossProfit"] = df["TotalSalesDollars"] - df["TotalPurchaseDollars"]

    df["ProfitMargin"] = np.where(
        df["TotalSalesDollars"] != 0,
        (df["GrossProfit"] / df["TotalSalesDollars"]) * 100,
        0,
    )

    df["StockTurnover"] = np.where(
        df["TotalPurchaseQuantity"] != 0,
        df["TotalSalesQuantity"] / df["TotalPurchaseQuantity"],
        0,
    )

    df["SalesToPurchaseRatio"] = np.where(
        df["TotalPurchaseDollars"] != 0,
        df["TotalSalesDollars"] / df["TotalPurchaseDollars"],
        0,
    )

    return df

# --------------------------------------------------------
# Main script
# --------------------------------------------------------
if __name__ == "__main__":
    try:
        logging.info("Connecting to database...")
        conn = sqlite3.connect("inventory.db")

        logging.info("Creating Vendor Summary DataFrame...")
        summary_df = create_vendor_summary(conn)
        logging.info("Initial summary shape: %s", summary_df.shape)

        logging.info("Cleaning & enriching data...")
        clean_df = clean_data(summary_df)
        logging.info("Data after cleaning:\n%s", clean_df.head())

        logging.info("Ingesting data into database table 'vendor_sales_summary'...")
        ingest_db(clean_df, "vendor_sales_summary", conn)

        logging.info("Process completed successfully.")
    except Exception:
        logging.exception("An error occurred while processing vendor summary.")
    finally:
        if "conn" in locals():
            conn.close()
            logging.info("Database connection closed.")
