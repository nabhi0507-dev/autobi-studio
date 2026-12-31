import re
import pandas as pd

_NULL_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-", "--", "unknown"}
_CURRENCY_RE = re.compile(r"^[\$\€\£\₹\s,]+|[\s,%]+$")


def _try_coerce_numeric(series: pd.Series) -> pd.Series:
    non_null = series.dropna()
    if non_null.empty:
        return series
    cleaned = non_null.astype(str).str.replace(r"[\$\€\£\₹,\s]", "", regex=True)
    coerced = pd.to_numeric(cleaned, errors="coerce")
    # Only convert if at least 75% of non-null values are valid numbers
    if coerced.notna().mean() >= 0.75:
        full_cleaned = series.astype(str).str.replace(r"[\$\€\£\₹,\s]", "", regex=True)
        return pd.to_numeric(full_cleaned, errors="coerce")
    return series


def deterministic_clean(raw_df: pd.DataFrame) -> dict:
    df = raw_df.copy()

    # 1. Standardize column names
    df.columns = [
        str(c).strip().lower().replace(" ", "_").replace("-", "_")
        for c in df.columns
    ]

    # 2. Trim whitespace, normalize null-like tokens, and coerce messy numeric columns
    for col in df.select_dtypes(include=["object", "string"]).columns:
        df[col] = df[col].apply(
            lambda x: None
            if (isinstance(x, str) and x.strip().lower() in _NULL_TOKENS)
            else (x.strip() if isinstance(x, str) else x)
        )
        df[col] = _try_coerce_numeric(df[col])

    # 3. Remove exact duplicates (tracked for reconciliation)
    before_dedup = len(df)
    df_dedup = df.drop_duplicates().copy()
    exact_dupes_removed = before_dedup - len(df_dedup)

    # 4. Quarantine rows where ALL values are null
    all_null_mask = df_dedup.isna().all(axis=1)
    quarantine_df = df_dedup[all_null_mask].copy()
    clean_df = df_dedup[~all_null_mask].copy()

    numeric_cols = clean_df.select_dtypes(include=["number"]).columns.tolist()

    return {
        "clean_df": clean_df,
        "quarantine_df": quarantine_df,
        "exact_dupes_removed": exact_dupes_removed,
        "numeric_cols": numeric_cols,
        "normalized_raw_df": df,
    }
