import pandas as pd
import numpy as np
import sqlalchemy
from sqlalchemy import text
import openpyxl
import config
from cosmo.utils import bb
from datetime import date

engine = config.get_engine()
INPUT TABLE = "breadth_aggregator.breadth_inputs"
today = date.today().strftime("%Y-%m-%d")

def load_excel()

market = bb.fetch('SPX Index', 'PX_LAST', sdate = '1990-01-01', edate = today)

spx = market[('SPX Index', 'PX_LAST')].copy()
spx.index = pd.to_datetime(spx.index).date
spx_df = spx.reset_index()
spx_df.columns = ["date", "sp500_close"]

df = pd.read_excel(config.xl, sheet_name="Breadth Inputs", header=3)
print(df.head())
print(df.columns.tolist())

df = df.rename(columns={
    "Date":     "date",
    "% Above 50d SMA": "breadth_50",
    "% Above 200d SMA": "breadth_200",
    "% New 6m Highs": "new_6m_highs",
    "% New 6m Lows": "new_6m_lows",
    "McClellan Summation": "mc_sum"
})
print(df.columns.tolist())

df = df[["date", "breadth_50", "breadth_200", "new_6m_highs", "new_6m_lows", "mc_sum"]]
df["date"] = pd.to_datetime(df["date"], errors='coerce').dt.date
df = df.dropna(subset=["date"])
df = df.merge(spx_df, on="date", how="left")

engine = config.get_engine()
try:
    df.to_sql(
        name="breadth_inputs",
        schema="breadth_aggregator",
        con=engine,
        if_exists="append",
        index=False,
        method="multi",
    )
    print(f"Loaded {len(df)} rows into breadth_inputs.")
    print(f"Date range: {df['date'].min()} -> {df['date'].max()}")
    print(f"Rows with sp500_close: {df['sp500_close'].notna().sum()}")
except Exception as e:
    print("ERROR:", e)