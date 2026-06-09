import pandas as pd
import numpy as np
import psycopg2
from sqlalchemy import create_engine, text
import config

engine = config.get_engine()

INPUT_TABLE = "breadth_aggregator.breadth_inputs"
OUTPUT_TABLE = "breadth_aggregator.score"

def load_data(engine) -> pd.DataFrame:
    query = f"""
        SELECT date, breadth_50, sp500_close
        FROM {INPUT_TABLE}
        WHERE breadth_50 IS NOT NULL
        """
    df = pd.read_sql(query, engine, parse_dates=['date'])
    df = df.drop_duplicates(subset='date').sort_values("date").reset_index(drop=True)
    df["breadth_50"] = df["breadth_50"].ffill()
    df["sp500_close"] = df["sp500_close"].ffill()
    df = df.dropna(subset=["breadth_50"])
    df = df.dropna(subset=['sp500_close'])
    print(df.head())
    return df

def compute_c1(df: pd.DataFrame) -> pd.DataFrame:
    rolling_min = df['breadth_50'].rolling(21).min()
    df['c1_score'] = (rolling_min <= 20).astype(int)
    df = df.dropna(subset=['c1_score']).copy()
    print(f"C1: {len(df)} rows scored \ "
          f"signals triggered: {df['c1_score'].sum()}"
          f"({df['c1_score'].mean()*100:.1f}% of history)")
    return df[['date', 'c1_score']]

def upsert_scores(df: pd.DataFrame, engine) -> None:
    rows = df.to_dict(orient='records')
    upsert_sql = text(f"""
        INSERT INTO {OUTPUT_TABLE} (date, c1_score)
        VALUES (:date, :c1_score)
        ON CONFLICT (date)
        DO UPDATE SET c1_score = EXCLUDED.c1_score
    """)

    with engine.begin() as conn:
        conn.execute(upsert_sql, rows)

    print(f"C1: {len(df)} rows upserted ")

def compute(engine) -> None:
    df = load_data(engine)
    scored = compute_c1(df)
    upsert_scores(scored, engine)

if __name__ == "__main__":
    compute(engine)