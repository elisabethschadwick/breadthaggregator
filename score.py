import pandas as pd
import numpy as np
import psycopg2
from sqlalchemy import create_engine, text
import config

engine = config.get_engine()

INPUT_TABLE = "breadth_aggregator.breadth_inputs"
OUTPUT_TABLE = "breadth_aggregator.score"

def load_inputs(engine) -> pd.DataFrame:
    query = f"""
        SELECT * FROM {INPUT_TABLE}
        ORDER BY date ASC
    """
    df = pd.read_sql(query, engine, parse_dates=["date"])
    df = df.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
    print(f"Loaded {len(df)} rows from {INPUT_TABLE}")
    print(f"Date range: {df['date'].min().date()} -> {df['date'].max().date()}")
    print(df[["new_6m_highs", "new_6m_lows"]].notna().sum())
    print(df[["new_6m_highs", "new_6m_lows"]].describe())
    overlap = df[df["breadth_200"].notna() & df["sp500_close"].notna()]
    print(f"Rows where both breadth_200 and sp500_close exist: {len(overlap)}")
    print(overlap[["date", "breadth_200", "sp500_close"]].head(5))
    print(df[["breadth_200", "sp500_close"]].notna().sum())
    print(df[["breadth_200", "sp500_close"]].first_valid_index())
    return df

def stochastic(series: pd.Series, window: int) -> pd.Series:
    lo = series.rolling(window, min_periods=window).min()
    hi = series.rolling(window, min_periods=window).max()
    denom = (hi - lo).replace(0, np.nan)
    return (series - lo) / denom

def divergence_pipeline(breadth: pd.Series, price: pd.Series):
    b_stoch = stochastic(breadth, 200)
    p_stoch = stochastic(price, 200)
    div = b_stoch - p_stoch
    print(f" div non-null: {div.notna().sum()}")
    pct_rank = div.expanding().rank(pct=True)
    roll_min = pct_rank.rolling(63, min_periods=63).min()
    print(f"pct_rank non-null: {pct_rank.notna().sum()}")
    print(f"roll_min non-null: {roll_min.notna().sum()}")
    print(f"roll_min <= 0.05: {(roll_min <= 0.05).sum()}")
    score = (~(roll_min <= 0.05)).astype(float)
    score[roll_min.isna()] = np.nan
    return div, pct_rank, roll_min, score

def compute_score(df: pd.DataFrame) -> pd.DataFrame:

    out = df.copy()

    out["c1_21d_min"] = out["breadth_50"].rolling(21, min_periods=21).min()
    out["c1_score"] = (out["c1_21d_min"] <= 20).astype(float)
    out.loc[out["c1_21d_min"].isna(), "c1_score"] = np.nan

    out["c2_63_min"] = out["breadth_200"].rolling(63, min_periods=63).min()
    out["c2_score"] = (out["c2_63_min"] <= 20).astype(float) *2
    out.loc[out["c2_63_min"].isna(), "c2_score"] = np.nan

    mask_c3 = out["breadth_200"].notna() & out["sp500_close"].notna()
    subset_c3 = out[mask_c3].copy()
    c3 = divergence_pipeline(subset_c3["breadth_200"], subset_c3["sp500_close"])
    out.loc[mask_c3, "c3_divergence"] = c3[0].values
    out.loc[mask_c3, "c3_pct_rank"] = c3[1].values
    out.loc[mask_c3, "c3_63d_min_pct"] = c3[2].values
    out.loc[mask_c3, "c3_score"] = c3[3].values

    # C4
    mask_c4_raw = out["new_6m_highs"].notna() & out["new_6m_lows"].notna() & out["sp500_close"].notna()
    subset_c4 = out[mask_c4_raw].copy()
    hl_net = subset_c4["new_6m_highs"] - subset_c4["new_6m_lows"]
    subset_c4["hl_net_sma50"] = hl_net.rolling(50, min_periods=50).mean()
    mask_c4 = subset_c4["hl_net_sma50"].notna()
    subset_c4_valid = subset_c4[mask_c4].copy()
    c4 = divergence_pipeline(subset_c4_valid["hl_net_sma50"], subset_c4_valid["sp500_close"])
    out.loc[subset_c4_valid.index, "hl_net_sma50"] = subset_c4_valid["hl_net_sma50"].values
    out.loc[subset_c4_valid.index, "c4_divergence"] = c4[0].values
    out.loc[subset_c4_valid.index, "c4_pct_rank"] = c4[1].values
    out.loc[subset_c4_valid.index, "c4_63d_min_pct"] = c4[2].values
    out.loc[subset_c4_valid.index, "c4_score"] = c4[3].values

    mask_c5 = out["mc_sum"].notna() & out["sp500_close"].notna()
    subset_c5 = out[mask_c5].copy()
    c5 = divergence_pipeline(subset_c5["mc_sum"], subset_c5["sp500_close"])
    out.loc[mask_c5, "c5_divergence"] = c5[0].values
    out.loc[mask_c5, "c5_pct_rank"] = c5[1].values
    out.loc[mask_c5, "c5_63d_min_pct"] = c5[2].values
    out.loc[mask_c5, "c5_score"] = c5[3].values

    score_cols = ["c1_score", "c2_score", "c3_score", "c4_score", "c5_score"]
    out["breadth_aggregator"] = out[score_cols].sum(axis=1)

    has_all = out[score_cols].notna().all(axis=1)
    out.loc[~has_all, "breadth_aggregator"] = np.nan
    return out

OUTPUT_COLS = [
    "date", "breadth_50", "breadth_200", "new_6m_highs", "new_6m_lows", "mc_sum", "sp500_close",
    "c1_21d_min", "c1_score",
    "c2_63_min", "c2_score",
    "c3_divergence", "c3_pct_rank", "c3_63d_min_pct", "c3_score",
    "hl_net_sma50", "c4_divergence", "c4_pct_rank", "c4_63d_min_pct", "c4_score",
    "c5_divergence", "c5_pct_rank", "c5_63d_min_pct", "c5_score", "breadth_aggregator"
]

def write_scores(df: pd.DataFrame, engine):
    schema, table = OUTPUT_TABLE.split(".")
    scored = df[OUTPUT_COLS].dropna(subset=["breadth_aggregator"])

    with engine.begin() as conn:
        conn.execute(text(f" CREATE SCHEMA IF NOT EXISTS {config.PG_SCHEMA}"))
        conn.execute(text(f" DROP TABLE IF EXISTS {OUTPUT_TABLE}"))
    scored.to_sql(
        name=table,
        con=engine,
        schema= config.PG_SCHEMA,
        if_exists="replace",
        index=False,
        method="multi",
        chunksize=1000,
    )

    print(f"Written {len(scored)} rows to {OUTPUT_TABLE}")
    print(f"Score distribution:\n{scored['breadth_aggregator'].value_counts().sort_index().to_string()}")

def run():
    engine = config.get_engine()
    raw    = load_inputs(engine)
    print(raw[["date", "breadth_200", "sp500_close", "mc_sum"]].notna().sum())
    print()
    print(raw[["date", "breadth_200", "sp500_close", "mc_sum"]].dropna().head(3).to_string())
    scored = compute_score(raw)   # <-- match whatever your def is called

    score_cols = ["c1_score", "c2_score", "c3_score", "c4_score", "c5_score", "breadth_aggregator"]
    print(scored[score_cols].notna().sum())
    print()
    print(scored[score_cols].tail(20).to_string())
    print(raw[["date", "breadth_50", "breadth_200"]].tail(10).to_string())
    print(scored[["date", "c1_score", "c2_score", "c3_score", "c4_score", "c5_score", "breadth_aggregator"]]
          .query("breadth_aggregator >= 3")
          .head(30)
          .to_string())
    print(scored[["date", "c1_score", "c2_score", "c3_score", "c4_score", "c5_score", "breadth_aggregator"]]
          .query("breadth_aggregator >= 4 and date.dt.year >= 2007")
          .head(30)
          .to_string())
    print(scored[scored["date"].dt.year == 2020]
          [["date", "c1_score", "c2_score", "c3_score", "c4_score", "c5_score", "breadth_aggregator"]]
          .to_string())

if __name__ == "__main__":
    run()