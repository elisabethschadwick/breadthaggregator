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
        SELECT date, breadth_200, sp500_close
        FROM {INPUT_TABLE}
        WHERE breadth_200 IS NOT NULL
        """
    df = pd.read_sql(query, engine, parse_dates=['date'])
    df = df.drop_duplicates(subset='date').sort_values("date").reset_index(drop=True)
    df["breadth_200"] = df["breadth_200"].ffill()
    df['sp500_close'] = df['sp500_close'].ffill()
    df = df.dropna(subset=["breadth_200"])
    df = df.dropna(subset=['sp500_close'])
    print(df.head())
    return df

def compute_c3(df: pd.DataFrame) -> pd.DataFrame:

    low_b   = df['breadth_200'].rolling(window = 200, min_periods = 200).min()
    high_b  = df['breadth_200'].rolling(window = 200, min_periods = 200).max()
    stoch_b = (df['breadth_200'] - low_b) / (high_b - low_b)

    low_p   = df['sp500_close'].rolling(window=200, min_periods=200).min()
    high_p  = df['sp500_close'].rolling(window=200, min_periods=200).max()
    stoch_p = (df['sp500_close'] - low_p) / (high_p - low_p)

    divergence = stoch_b - stoch_p
    pct_rank = divergence.expanding().rank(pct=True)
    print(f"stoch_b non-NaN: {stoch_b.notna().sum()}")
    print(f"stoch_p non-NaN: {stoch_p.notna().sum()}")
    print(f"divergence non-NaN: {divergence.notna().sum()}, range: {divergence.min():.3f} to {divergence.max():.3f}")
    print(f"sp500_close nulls: {df['sp500_close'].isna().sum()}")
    print(f"sp500_close non-null: {df['sp500_close'].notna().sum()}")
    print(
        f"Date range of non-null sp500: {df[df['sp500_close'].notna()]['date'].min()} to {df[df['sp500_close'].notna()]['date'].max()}")

    rolling_min = pct_rank.rolling(window=63, min_periods=63).min()
    df['c3_score'] = (rolling_min > 0.05).astype(int)

    df = df.dropna(subset=['c3_score']).copy()
    signal_pct = (df['c3_score'] > 0).mean() * 100
    print(f"C3: {len(df)} rows scored | "
          f"signals triggered: {df['c3_score'].sum()} "
          f"({signal_pct:.1f}% of history)")
    return df[['date', 'c3_score']]

def upsert_scores(df: pd.DataFrame, engine) -> None:
    rows = df.to_dict(orient='records')
    upsert_sql = text(f"""
        INSERT INTO {OUTPUT_TABLE} (date, c3_score)
        VALUES (:date, :c3_score)
        ON CONFLICT (date)
        DO UPDATE SET c3_score = EXCLUDED.c3_score
    """)

    with engine.begin() as conn:
        conn.execute(upsert_sql, rows)

    print(f"C3: {len(df)} rows upserted ")

def compute(engine) -> None:
    df = load_data(engine)
    scored = compute_c3(df)
    upsert_scores(scored, engine)

if __name__ == "__main__":
    compute(engine)