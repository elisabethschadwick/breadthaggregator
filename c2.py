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
        SELECT date, breadth_200
        FROM {INPUT_TABLE}
        WHERE breadth_200 IS NOT NULL
          AND sp500_close IS NOT NULL
        """
    df = pd.read_sql(query, engine, parse_dates=['date'])
    df = df.drop_duplicates(subset='date').sort_values("date").reset_index(drop=True)
    df["breadth_200"] = df["breadth_200"].ffill()
    df = df.dropna(subset=['breadth_200'])
    print(df.head())
    return df

def compute_c2(df: pd.DataFrame) -> pd.DataFrame:
    rolling_min = df['breadth_200'].rolling(window=63, min_periods=63).min()
    debug = pd.DataFrame({
        'date': df['date'],
        'breadth_200': df['breadth_200'],
        'rolling_min': rolling_min
    })
    april = debug[(debug['date'] >= '2025-04-01') & (debug['date'] <= '2025-04-30')]
    print(april.to_string())

    # Check if threshold ever gets crossed
    print(f"\nRows where rolling_min <= 20: {(rolling_min <= 20).sum()}")
    print(f"Min value of rolling_min: {rolling_min.min()}")
    df['c2_score'] = (rolling_min <= 20).astype(int)*2
    df = df.dropna(subset=['c2_score']).copy()
    signal_pct = (df['c2_score'] > 0).mean() * 100
    print(f"C2: {len(df)} rows scored | "
          f"signals triggered: {df['c2_score'].sum()}"
          f"({signal_pct:.1f}% of history)")
    return df[['date', 'c2_score']]

def upsert_scores(df: pd.DataFrame, engine) -> None:
    rows = df.to_dict(orient='records')
    upsert_sql = text(f"""
        INSERT INTO {OUTPUT_TABLE} (date, c2_score)
        VALUES (:date, :c2_score)
        ON CONFLICT (date)
        DO UPDATE SET c2_score = EXCLUDED.c2_score
    """)

    with engine.begin() as conn:
        conn.execute(upsert_sql, rows)

    print(f"C2: {len(df)} rows upserted ")

def compute(engine) -> None:
    df = load_data(engine)
    scored = compute_c2(df)
    upsert_scores(scored, engine)

if __name__ == "__main__":
    compute(engine)