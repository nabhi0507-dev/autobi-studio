import hashlib
import re
import pandas as pd

PII_COL_PATTERNS = re.compile(
    r"(email|phone|mobile|ssn|aadhaar|pan|passport|credit_card|card_num|patient_name|full_name|address)",
    re.IGNORECASE,
)
EMAIL_REGEX = re.compile(r"^[\w\.-]+@[\w\.-]+\.\w+$")
PHONE_REGEX = re.compile(r"^\+?\d[\d\s\-]{7,14}\d$")


def _hash_value(val: object) -> str:
    if pd.isna(val):
        return ""
    return "PII_" + hashlib.sha256(str(val).encode("utf-8")).hexdigest()[:12]


def detect_and_mask_pii(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    masked_df = df.copy()
    masked_cols: list[str] = []

    for col in masked_df.columns:
        is_pii = bool(PII_COL_PATTERNS.search(str(col)))

        if not is_pii and masked_df[col].dtype == "object":
            sample = masked_df[col].dropna().astype(str).head(20)
            if not sample.empty:
                email_hits = sample.apply(lambda x: bool(EMAIL_REGEX.match(x.strip()))).mean()
                phone_hits = sample.apply(lambda x: bool(PHONE_REGEX.match(x.strip()))).mean()
                if email_hits >= 0.5 or phone_hits >= 0.5:
                    is_pii = True

        if is_pii:
            masked_df[col] = masked_df[col].apply(_hash_value)
            masked_cols.append(col)

    return masked_df, masked_cols
