import io
import re
from urllib.parse import urlparse, parse_qs
import pandas as pd
import requests

MAX_CONNECTOR_ROWS = 50_000
_GSHEET_ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9-_]+)")
_TABLE_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|EXECUTE|CALL)\b",
    re.IGNORECASE,
)


def sanitize_table_name(name: str, fallback: str = "live_data") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip().lower()).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"{fallback}_{cleaned}" if cleaned else fallback
    return cleaned[:60]


def build_google_sheet_csv_url(sheet_url: str) -> str:
    parsed = urlparse(sheet_url.strip())
    if parsed.scheme not in ("http", "https") or parsed.netloc not in (
        "docs.google.com",
        "www.docs.google.com",
    ):
        raise ValueError("URL must be a valid https://docs.google.com/spreadsheets/d/... link.")

    match = _GSHEET_ID_RE.search(parsed.path)
    if not match:
        raise ValueError("Could not extract spreadsheet ID from the Google Sheets URL.")
    sheet_id = match.group(1)

    gid = "0"
    qs = parse_qs(parsed.query)
    if "gid" in qs and qs["gid"]:
        gid = re.sub(r"[^0-9]", "", qs["gid"][0]) or "0"
    elif "gid=" in (parsed.fragment or ""):
        frag_gid = parsed.fragment.split("gid=")[-1]
        gid = re.sub(r"[^0-9]", "", frag_gid) or "0"

    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def fetch_google_sheet_df(sheet_url: str, max_rows: int = MAX_CONNECTOR_ROWS) -> pd.DataFrame:
    csv_url = build_google_sheet_csv_url(sheet_url)
    resp = requests.get(csv_url, timeout=20)
    if resp.status_code != 200:
        raise ValueError(
            f"Failed to fetch Google Sheet (HTTP {resp.status_code}). "
            "Ensure sharing is set to 'Anyone with the link can view'."
        )
    content_type = resp.headers.get("content-type", "").lower()
    if "text/html" in content_type:
        raise ValueError(
            "Google returned a login page instead of CSV. "
            "Set the sheet's sharing permission to 'Anyone with the link -> Viewer'."
        )
    df = pd.read_csv(io.BytesIO(resp.content), nrows=max_rows)
    if df.empty:
        raise ValueError("The Google Sheet is empty.")
    return df


def validate_postgres_query(query_or_table: str) -> str:
    text = query_or_table.strip().rstrip(";")
    if not text:
        raise ValueError("Provide a table name or a read-only SELECT query.")

    if _TABLE_NAME_RE.match(text):
        return f'SELECT * FROM "{text}"'

    if not text.upper().startswith(("SELECT ", "WITH ")):
        raise ValueError("Only read-only SELECT / WITH queries or a single table name are allowed.")
    if ";" in text:
        raise ValueError("Multiple SQL statements are not allowed.")
    if _FORBIDDEN_SQL_RE.search(text):
        raise ValueError("Write or DDL operations are strictly blocked on read-only connections.")
    return text


def fetch_postgres_df(
    connection_url: str,
    query_or_table: str,
    max_rows: int = MAX_CONNECTOR_ROWS,
) -> pd.DataFrame:
    try:
        import psycopg2
    except ImportError as exc:
        raise RuntimeError("psycopg2-binary is required for PostgreSQL connections.") from exc

    url = connection_url.strip()
    if not url.startswith(("postgresql://", "postgres://")):
        raise ValueError("Connection string must start with postgresql:// or postgres://")

    safe_select = validate_postgres_query(query_or_table)
    capped_sql = f"SELECT * FROM ({safe_select}) AS _autobi_sub LIMIT {int(max_rows)}"

    conn = psycopg2.connect(
        url,
        connect_timeout=10,
        options="-c default_transaction_read_only=on -c statement_timeout=15000",
    )
    try:
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute(capped_sql)
            cols = [desc[0] for desc in cur.description] if cur.description else []
            rows = cur.fetchall()
        df = pd.DataFrame(rows, columns=cols)
        if df.empty:
            raise ValueError("Query returned 0 rows.")
        return df
    finally:
        conn.close()


import hashlib

_PII_COL_KEYWORDS = (
    "email", "e_mail", "phone", "mobile", "tel", "ssn", "social_security",
    "credit_card", "card_number", "passport", "aadhaar", "pan", "dob", "birth_date",
)


def apply_connector_pii_shield(df: pd.DataFrame, tenant_id: str) -> tuple[pd.DataFrame, list[str]]:
    """Mask PII columns using the project's PII Shield or deterministic tenant-salted SHA-256."""
    # Try existing project PII shield modules first
    for mod_path, fn_name in (
        ("app.security.pii_shield", "mask_pii_dataframe"),
        ("app.security.pii_shield", "mask_pii"),
        ("app.data_engine.pii_shield", "mask_pii_dataframe"),
        ("app.data_engine.pii_shield", "mask_pii"),
    ):
        try:
            mod = __import__(mod_path, fromlist=[fn_name])
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                res = fn(df, tenant_id) if fn.__code__.co_argcount >= 2 else fn(df)
                if isinstance(res, tuple) and len(res) == 2:
                    return res[0], list(res[1])
        except Exception:
            continue

    # Deterministic tenant-salted SHA-256 fallback
    masked_df = df.copy()
    masked_cols: list[str] = []
    for col in masked_df.columns:
        col_lower = str(col).strip().lower()
        if any(kw in col_lower for kw in _PII_COL_KEYWORDS):
            masked_cols.append(col)
            masked_df[col] = masked_df[col].apply(
                lambda v: None
                if pd.isna(v)
                else hashlib.sha256(f"{tenant_id}:{v}".encode("utf-8")).hexdigest()[:16]
            )
    return masked_df, masked_cols
