import pandas as pd
import numpy as np
from sqlalchemy import text
from datetime import date
import config
from cosmo.utils import bb

engine = config.get_engine()
INPUT_TABLE = "breadth_aggregator.breadth_inputs"

def get_last_date(engine) -> str:
    with engine.connect() as conn:
        result = conn.execute(text(f"""
            SELECT MAX(date) FROM {INPUT_TABLE}
            WHERE sp500_close IS NOT NULL
        """)).scalar()
    return str(result) if result else "1990-01-01"

def fetch_bloomberg(sdate: str, edate: str) -> pd.DataFrame:
    spx = bb.fetch('SPX Index', "PX_LAST", sdate=sdate, edate=today)
    spx_df = spx[('SPX Index', 'PX_LAST')].copy()
    spx_df.index = pd.to_datetime(spx_df.index).date
    spx_df = spx_df.reset_index()
    spx_df.columns = ["date", "sp500_close"]

    #need to insert for tickers for other inputs
    return spx_df

def upsert(df: pd.DataFrame, engine) -> None:
    if df.empty:
        print("No new data found")
        return

    rows = df.where(pd.notnull(df), None).to_dict(orient='records')

    upsert_sql = (text(f"""
        INSERT INTO {INPUT_TABLE} (
            date, sp500_close
        )
        VALUES (
            :date, :sp500_close
        )
        ON CONFLICT (date) DO UPDATE SET
        sp500_close = EXCLUDED.sp500_close
    """))

    with engine.begin() as conn:
        conn.execute(upsert_sql, rows)
    print(f"Upserted {len(df)} rows")

def compute(engine) -> None:
    today = date.today().strftime("%Y-%m-%d")
    last_date = get_last_date(engine)
    print(f"Last date: {last_date}")
    if last_date == today:
        print("Already up to date")
        return
    df = fetch_bloomberg(sdate=last_date, edate=today)

    df = df[df["date"] > pd.to_datetime(last_date).date()]
    print(f"New rows: {len(df)}")
    if not df.empty:
        print(f"Date range: {df['date'].min()} -> {df['date'].max()}")

    upsert(df, engine)

if __name__ == "__main__":
    compute(engine)