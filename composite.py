import pandas as pd
from sqlalchemy import text
import config

engine = config.get_engine()

OUTPUT_TABLE = "breadth_aggregator.score"

SCORE_COLS = ['c1_score', 'c2_score','c3_score','c4_score','c5_score']

def load_scores(engine) -> pd.DataFrame:
    query = f"""
        SELECT date, {','.join(SCORE_COLS)}
        FROM {OUTPUT_TABLE}
        ORDER BY date
    """
    df = pd.read_sql(query, engine, parse_dates=['date'])
    df = df.drop_duplicates(subset='date').sort_values('date').reset_index(drop=True)
    return df

def compute_total(df: pd.DataFrame) -> pd.DataFrame:
    for col in SCORE_COLS:
        before = df[col].isna().sum()
        df[col] = df[col].ffill()
        after = df[col].isna().sum()
        print(f"{col}: {before} to {after}")

    complete_mask = df[SCORE_COLS].notna().all(axis=1)
    df = df[complete_mask].copy()

    df['composite'] = df[SCORE_COLS].sum(axis=1).astype(int)

    print(f"\nTotal rows scored: {len(df)}")
    return df[['date', 'composite']]

def upsert_total(df: pd.DataFrame, engine) -> None:
    rows = df.to_dict(orient='records')
    upsert_sql = text(f"""
        INSERT INTO {OUTPUT_TABLE} (date, composite)
        VALUES (:date,:composite)
        ON CONFLICT (date)
        DO UPDATE SET composite = EXCLUDED.composite
    """)
    with engine.begin() as conn:
        conn.execute(upsert_sql, rows)
    print(f"\nBreadth Aggregator: {len(df)} rows ")

def compute(engine) -> None:
    df = load_scores(engine)
    scored = compute_total(df)
    upsert_total(scored, engine)

if __name__ == "__main__":
    compute(engine)