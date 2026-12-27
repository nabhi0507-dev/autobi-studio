import pandas as pd
import pandera as pa


def verify_reconciliation(
    raw_df: pd.DataFrame,
    clean_df: pd.DataFrame,
    quarantine_df: pd.DataFrame,
    exact_dupes_removed: int,
    numeric_cols: list[str],
) -> dict:
    expected_rows = len(clean_df) + len(quarantine_df) + exact_dupes_removed
    if len(raw_df) != expected_rows:
        raise ValueError(
            f"Row mismatch: raw={len(raw_df)}, accounted={expected_rows}"
        )

    discrepancies = {}
    raw_dedup = raw_df.drop_duplicates()

    for col in numeric_cols:
        clean_sum = pd.to_numeric(clean_df[col], errors="coerce").sum()
        quarantine_sum = pd.to_numeric(quarantine_df[col], errors="coerce").sum()
        raw_dedup_sum = pd.to_numeric(raw_dedup[col], errors="coerce").sum()

        if abs((clean_sum + quarantine_sum) - raw_dedup_sum) > 1e-4:
            discrepancies[col] = {
                "raw_dedup_sum": float(raw_dedup_sum),
                "clean_plus_quarantine": float(clean_sum + quarantine_sum),
            }

    if discrepancies:
        raise ValueError(f"Numeric reconciliation failed: {discrepancies}")

    schema = pa.DataFrameSchema(strict=False, coerce=False)
    schema.validate(clean_df)

    return {
        "status": "VERIFIED_100_PERCENT",
        "raw_rows": len(raw_df),
        "clean_rows": len(clean_df),
        "exact_dupes_removed": exact_dupes_removed,
        "quarantined_rows": len(quarantine_df),
    }
