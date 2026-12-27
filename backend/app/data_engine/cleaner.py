import pandas as pd


def deterministic_clean(raw_df: pd.DataFrame) -> dict:
    df = raw_df.copy()

    # 1. Standardize column names
    df.columns = [
        str(c).strip().lower().replace(" ", "_").replace("-", "_")
        for c in df.columns
    ]

    # 2. Trim whitespace on string columns
    for col in df.select_dtypes(include=["object"]).columns:
        df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)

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
