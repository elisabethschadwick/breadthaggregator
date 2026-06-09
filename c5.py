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
        SELECT date, mc_sum, sp500_close
        FROM {INPUT_TABLE}
        WHERE mc_sum IS NOT NULL
            AND sp500_close IS NOT NULL
        """
    df = pd.read_sql(query, engine, parse_dates=['date'])
    df = df.drop_duplicates(subset='date').sort_values("date").reset_index(drop=True)
    df["mc_sum"] = df["mc_sum"].ffill()
    df['sp500_close'] = df['sp500_close'].ffill()
    df = df.dropna(subset=['mc_sum'])
    df = df.dropna(subset=['sp500_close'])
    print(df.head())
    return df

def compute_c5(df: pd.DataFrame) -> pd.DataFrame:

    low_b   = df['mc_sum'].rolling(window = 200, min_periods = 200).min()
    high_b  = df['mc_sum'].rolling(window = 200, min_periods = 200).max()
    stoch_b = (df['mc_sum'] - low_b) / (high_b - low_b)

    low_p   = df['sp500_close'].rolling(window=200, min_periods=200).min()
    high_p  = df['sp500_close'].rolling(window=200, min_periods=200).max()
    stoch_p = (df['sp500_close'] - low_p) / (high_p - low_p)

    divergence = stoch_b - stoch_p
    pct_rank = divergence.expanding().rank(pct=True)

    rolling_min = pct_rank.rolling(window=63, min_periods=63).min()
    df['c5_score'] = (rolling_min > 0.05).astype(int)

    df = df.dropna(subset=['c5_score']).copy()
    signal_pct = (df['c5_score'] > 0).mean() * 100
    print(f"C5: {len(df)} rows scored | "
          f"signals triggered: {df['c5_score'].sum()} "
          f"({signal_pct:.1f}% of history)")
    return df[['date', 'c5_score']]

def upsert_scores(df: pd.DataFrame, engine) -> None:
    rows = df.to_dict(orient='records')
    upsert_sql = text(f"""
        INSERT INTO {OUTPUT_TABLE} (date, c5_score)
        VALUES (:date, :c5_score)
        ON CONFLICT (date)
        DO UPDATE SET c5_score = EXCLUDED.c5_score
    """)

    with engine.begin() as conn:
        conn.execute(upsert_sql, rows)

    print(f"C5: {len(df)} rows upserted ")

def compute(engine) -> None:
    df = load_data(engine)
    scored = compute_c5(df)
    upsert_scores(scored, engine)

if __name__ == "__main__":
    compute(engine)