import pandas as pd
import numpy as np
import sqlalchemy
from sqlalchemy import text
import openpyxl
import config
from cosmo.utils import bb
from datetime import date

engine = config.get_engine()
INPUT_TABLE = "breadth_aggregator.breadth_inputs"
today = date.today().strftime("%Y-%m-%d")

def load_excel(path: str) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name="Breadth Inputs", header=3)
    df = df.rename(columns={
        "Date":         "date",
        "% Above 50d SMA": "breadth_50",
        "% Above 200d SMA": "breadth_200",
        "% New 6m Highs": "new_6m_highs",
        "% New 6m Lows": "new_6m_lows",
        "McClellan Summation": "mc_sum"
    })
    df = df[["date", "breadth_50", "breadth_200", "new_6m_highs", "new_6m_lows", "mc_sum"]]
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df = df.dropna(subset=["date"])
    return df

def load_bberg(sdate: str, edate: str) -> pd.DataFrame:
    from cosmo.utils import bb
    market = bb.fetch('SPX Index', 'PX_LAST', sdate=sdate, edate=edate)
    spx = market[('SPX Index', 'PX_LAST')].copy()
    spx.index = pd.to_datetime(spx.index).date
    spx_df = spx.reset_index()
    spx_df.columns = ["date", "sp500_close"]
    return spx_df

def upsert(df: pd.DataFrame, engine) -> None:
    rows = df.where(pd.notnull(df), None).to_dict(orient="records")
    upsert_sql = text(f"""
        INSERT INTO {INPUT_TABLE} (
            date, breadth_50, breadth_200, new_6m_highs, new_6m_lows, mc_sum, sp500_close
        )
        VALUES (
            :date, :breadth_50, :breadth_200, :new_6m_highs, :new_6m_lows, :mc_sum, :sp500_close
        )
        ON CONFLICT (date)
        DO UPDATE SET
            breadth_50 = EXCLUDED.breadth_50,
            breadth_200 = EXCLUDED.breadth_200,
            new_6m_highs = EXCLUDED.new_6m_highs,
            new_6m_lows = EXCLUDED.new_6m_lows,
            mc_sum = EXCLUDED.mc_sum,
            sp500_close = EXCLUDED.sp500_close
        """)
    with engine.begin() as conn:
        conn.execute(upsert_sql, rows)
    print(f"Upserted {len(rows)} rows")

def compute(engine) -> None:
    df = load_excel(config.xl)
    spx_df = load_bberg(sdate="1990-01-01", edate=today)
    df = df.merge(spx_df, on="date", how="left")
    df = df.drop_duplicates(subset="date", keep="last")

    breadth_cols = ["breadth_50", "breadth_200", "new_6m_highs", "new_6m_lows", "mc_sum"]
    non_trading = df["sp500_close"].isna()
    df.loc[non_trading, breadth_cols] = np.nan

    with engine.begin() as conn:
        conn.execute(text(f" TRUNCATE {INPUT_TABLE} CASCADE"))

    upsert(df, engine)

if __name__ == "__main__":
    compute(engine)