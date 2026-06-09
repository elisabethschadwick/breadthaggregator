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
        SELECT date, new_6m_highs, new_6m_lows, sp500_close
        FROM {INPUT_TABLE}
        WHERE new_6m_highs IS NOT NULL
            AND new_6m_lows IS NOT NULL
        """
    df = pd.read_sql(query, engine, parse_dates=['date'])
    df = df.drop_duplicates(subset='date').sort_values("date").reset_index(drop=True)
    df["new_6m_highs"] = df["new_6m_highs"].ffill()
    df["new_6m_lows"] = df["new_6m_lows"].ffill()
    df['sp500_close'] = df['sp500_close'].ffill()
    df = df.dropna(subset=['new_6m_highs'])
    df = df.dropna(subset=['new_6m_lows'])
    df = df.dropna(subset=['sp500_close'])
    print(df.head())
    return df

def compute_c4(df: pd.DataFrame) -> pd.DataFrame:
    net = df["new_6m_highs"] - df["new_6m_lows"]
    #net_sma = net.rolling(window=50,min_periods=50).mean()

    low_b   = net.rolling(window = 50, min_periods = 50).min()
    high_b  = net.rolling(window = 50, min_periods = 50).max()
    stoch_b = (net - low_b) / (high_b - low_b)

    low_p   = df['sp500_close'].rolling(window=200, min_periods=200).min()
    high_p  = df['sp500_close'].rolling(window=200, min_periods=200).max()
    stoch_p = (df['sp500_close'] - low_p) / (high_p - low_p)

    divergence = stoch_b - stoch_p
    pct_rank = divergence.expanding().rank(pct=True)

    rolling_min = pct_rank.rolling(window=63, min_periods=63).min()
    df['c4_score'] = (rolling_min > 0.05).astype(int)
    # Add this debug block to compute_c4 before the scoring line
    debug = pd.DataFrame({
        'date': df['date'],
        'net_sma': net,
        'stoch_b': stoch_b,
        'stoch_p': stoch_p,
        'divergence': divergence,
        'pct_rank': pct_rank,
        'rolling_min': rolling_min
    })
    july = debug[(debug['date'] >= '2025-07-01') & (debug['date'] <= '2025-07-15')]
    print(july.to_string())
    df = df.dropna(subset=['c4_score']).copy()
    signal_pct = (df['c4_score'] > 0).mean() * 100
    print(f"C4: {len(df)} rows scored | "
          f"signals triggered: {df['c4_score'].sum()} "
          f"({signal_pct:.1f}% of history)")
    return df[['date', 'c4_score']]

def upsert_scores(df: pd.DataFrame, engine) -> None:
    rows = df.to_dict(orient='records')
    upsert_sql = text(f"""
        INSERT INTO {OUTPUT_TABLE} (date, c4_score)
        VALUES (:date, :c4_score)
        ON CONFLICT (date)
        DO UPDATE SET c4_score = EXCLUDED.c4_score
    """)

    with engine.begin() as conn:
        conn.execute(upsert_sql, rows)

    print(f"C4: {len(df)} rows upserted ")

def compute(engine) -> None:
    df = load_data(engine)
    scored = compute_c4(df)
    upsert_scores(scored, engine)

if __name__ == "__main__":
    compute(engine)