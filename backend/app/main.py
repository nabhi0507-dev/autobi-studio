import io
import re
from typing import Any
import pandas as pd
from fastapi.responses import JSONResponse
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from app.api.routes_auth import router as auth_router
from app.api.routes_dashboard import router as dashboard_router
from app.api.routes_connectors import router as connectors_router
from app.auth.rbac import require_roles
from app.data_engine.cleaner import deterministic_clean
from app.data_engine.reconciliation import verify_reconciliation
from app.data_engine.workspace_manager import (
    get_sandboxed_connection,
    nuke_workspace,
)
from app.security.audit_logger import log_audit_event
from app.security.pii_shield import detect_and_mask_pii
from app.security.sql_guardrail import validate_readonly_sql

app = FastAPI(title="AutoBI Studio API", version="0.3.0")
app.include_router(auth_router)
app.include_router(dashboard_router)
app.include_router(connectors_router)

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=400,
        content={"detail": f"{type(exc).__name__}: {exc}"},
    )


MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
_NUMERIC_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")



def _sanitize_table_name(raw_name: str) -> str:
    stem = raw_name.rsplit(".", 1)[0].strip().lower()
    cleaned = re.sub(r"[^a-z0-9_]+", "_", stem).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"t_{cleaned}" if cleaned else "dataset"
    if cleaned in {"raw_data", "quarantine_rows"}:
        cleaned = f"user_{cleaned}"
    return cleaned


def _sanitize_csv_formulas(df: pd.DataFrame) -> pd.DataFrame:
    """Neutralize Excel/CSV formula injection (=, +, -, @) in string columns without altering numbers."""
    for col in df.select_dtypes(include=["object", "string"]).columns:
        df[col] = df[col].apply(
            lambda v: f"'{v}"
            if isinstance(v, str)
            and len(v) > 0
            and v[0] in ("=", "+", "-", "@")
            and not _NUMERIC_RE.match(v.strip())
            else v
        )
    return df


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response



class QueryRequest(BaseModel):
    sql: str


@app.get("/health")
def health():
    return {"status": "ok"}


def _ingest_dataframe(
    tenant_id: str,
    raw_df: pd.DataFrame,
    named_table: str,
) -> dict[str, Any]:
    sanitized_df = _sanitize_csv_formulas(raw_df.copy())
    masked_df, pii_cols = detect_and_mask_pii(sanitized_df)
    result = deterministic_clean(masked_df)

    reconciliation = verify_reconciliation(
        raw_df=result["normalized_raw_df"],
        clean_df=result["clean_df"],
        quarantine_df=result["quarantine_df"],
        exact_dupes_removed=result["exact_dupes_removed"],
        numeric_cols=result["numeric_cols"],
    )

    con = get_sandboxed_connection(tenant_id, read_only=False)
    try:
        con.register("raw_view", result["normalized_raw_df"])
        con.register("clean_view", result["clean_df"])
        con.register("quarantine_view", result["quarantine_df"])
        con.execute("CREATE OR REPLACE TABLE raw_data AS SELECT * FROM raw_view")
        con.execute("CREATE OR REPLACE TABLE clean_data AS SELECT * FROM clean_view")
        if named_table != "clean_data":
            con.execute(f'CREATE OR REPLACE TABLE "{named_table}" AS SELECT * FROM clean_view')
        con.execute("CREATE OR REPLACE TABLE quarantine_rows AS SELECT * FROM quarantine_view")
    finally:
        con.close()

    return {
        "table_name": named_table,
        "pii_masked_columns": pii_cols,
        "reconciliation": reconciliation,
        "schema_metadata": {
            col: str(dtype) for col, dtype in result["clean_df"].dtypes.items()
        },
    }


def _ingest_dataframe(
    tenant_id: str,
    raw_df: pd.DataFrame,
    named_table: str,
) -> dict[str, Any]:
    sanitized_df = _sanitize_csv_formulas(raw_df.copy())
    masked_df, pii_cols = detect_and_mask_pii(sanitized_df)
    result = deterministic_clean(masked_df)

    reconciliation = verify_reconciliation(
        raw_df=result["normalized_raw_df"],
        clean_df=result["clean_df"],
        quarantine_df=result["quarantine_df"],
        exact_dupes_removed=result["exact_dupes_removed"],
        numeric_cols=result["numeric_cols"],
    )

    con = get_sandboxed_connection(tenant_id, read_only=False)
    try:
        con.register("raw_view", result["normalized_raw_df"])
        con.register("clean_view", result["clean_df"])
        con.register("quarantine_view", result["quarantine_df"])
        con.execute("CREATE OR REPLACE TABLE raw_data AS SELECT * FROM raw_view")
        con.execute("CREATE OR REPLACE TABLE clean_data AS SELECT * FROM clean_view")
        if named_table != "clean_data":
            con.execute(f'CREATE OR REPLACE TABLE "{named_table}" AS SELECT * FROM clean_view')
        con.execute("CREATE OR REPLACE TABLE quarantine_rows AS SELECT * FROM quarantine_view")
    finally:
        con.close()

    return {
        "table_name": named_table,
        "pii_masked_columns": pii_cols,
        "reconciliation": reconciliation,
        "schema_metadata": {
            col: str(dtype) for col, dtype in result["clean_df"].dtypes.items()
        },
    }


@app.post("/data/upload")
async def upload_csv(
    file: UploadFile = File(...),
    table_name: str | None = Form(default=None),
    owner: dict[str, Any] = Depends(require_roles("owner")),
):
    fname = (file.filename or "").lower()
    if not fname.endswith((".csv", ".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Only CSV and Excel (.xlsx, .xls) files are supported.")

    tenant_id = owner["tenant_id"]
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 25 MB security limit.")

    ingested: list[dict[str, Any]] = []
    if fname.endswith(".csv"):
        raw_df = pd.read_csv(io.BytesIO(content))
        named_table = _sanitize_table_name(table_name or file.filename)
        ingested.append(_ingest_dataframe(tenant_id, raw_df, named_table))
    else:
        sheets = pd.read_excel(io.BytesIO(content), sheet_name=None)
        non_empty = [(name, df) for name, df in sheets.items() if not df.empty]
        if not non_empty:
            raise HTTPException(status_code=400, detail="Excel workbook contains no data.")
        for sheet_name, sheet_df in non_empty:
            t_name = _sanitize_table_name(table_name if (len(non_empty) == 1 and table_name) else sheet_name)
            ingested.append(_ingest_dataframe(tenant_id, sheet_df, t_name))

    primary = ingested[-1]
    log_audit_event(
        tenant_id,
        owner["email"],
        owner["role"],
        "DATA_UPLOAD",
        {
            "filename": file.filename,
            "tables_ingested": [t["table_name"] for t in ingested],
            "pii_masked_columns": primary["pii_masked_columns"],
            "reconciliation": primary["reconciliation"],
        },
    )

    return {
        "tenant_id": tenant_id,
        "table_name": primary["table_name"],
        "tables_ingested": ingested,
        "pii_masked_columns": primary["pii_masked_columns"],
        "reconciliation": primary["reconciliation"],
        "schema_metadata": primary["schema_metadata"],
    }


@app.post("/data/load-sample")
def load_sample_workspace(owner: dict[str, Any] = Depends(require_roles("owner"))):
    tenant_id = owner["tenant_id"]
    customers_df = pd.DataFrame(
        [
            {"customer_id": "C001", "customer_name": "Aarav Sharma", "email": "aarav@acme.in", "region": "South", "segment": "Enterprise"},
            {"customer_id": "C002", "customer_name": "Priya Nair", "email": "priya@retail.in", "region": "West", "segment": "SMB"},
            {"customer_id": "C003", "customer_name": "Rohan Verma", "email": "rohan@tech.in", "region": "North", "segment": "Enterprise"},
            {"customer_id": "C004", "customer_name": "Meera Iyer", "email": "meera@studio.in", "region": "South", "segment": "Mid-Market"},
            {"customer_id": "C005", "customer_name": "Kabir Das", "email": "kabir@logistics.in", "region": "East", "segment": "SMB"},
        ]
    )
    orders_df = pd.DataFrame(
        [
            {"order_id": "O1001", "customer_id": "C001", "category": "Cloud BI", "revenue": 12500.0, "units": 5, "order_month": "2026-01"},
            {"order_id": "O1002", "customer_id": "C002", "category": "Analytics", "revenue": 4200.0, "units": 2, "order_month": "2026-01"},
            {"order_id": "O1003", "customer_id": "C003", "category": "Cloud BI", "revenue": 18900.0, "units": 8, "order_month": "2026-02"},
            {"order_id": "O1004", "customer_id": "C001", "category": "AI Copilot", "revenue": 9500.0, "units": 3, "order_month": "2026-02"},
            {"order_id": "O1005", "customer_id": "C004", "category": "Analytics", "revenue": 7800.0, "units": 4, "order_month": "2026-03"},
            {"order_id": "O1006", "customer_id": "C005", "category": "AI Copilot", "revenue": 6100.0, "units": 2, "order_month": "2026-03"},
            {"order_id": "O1007", "customer_id": "C003", "category": "Analytics", "revenue": 14300.0, "units": 6, "order_month": "2026-04"},
        ]
    )

    c_res = _ingest_dataframe(tenant_id, customers_df, "sample_customers")
    o_res = _ingest_dataframe(tenant_id, orders_df, "sample_orders")

    log_audit_event(
        tenant_id,
        owner["email"],
        owner["role"],
        "LOAD_SAMPLE_WORKSPACE",
        {"tables": ["sample_customers", "sample_orders"]},
    )
    return {
        "tenant_id": tenant_id,
        "tables_ingested": [c_res, o_res],
        "message": "Loaded sample_customers and sample_orders (joinable on customer_id).",
    }

@app.post("/data/query")
def query_data(
    req: QueryRequest,
    user: dict[str, Any] = Depends(require_roles("owner", "analyst")),
):
    tenant_id = user["tenant_id"]
    try:
        safe_sql = validate_readonly_sql(req.sql)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    con = get_sandboxed_connection(tenant_id, read_only=True)
    try:
        df = con.execute(safe_sql).df()
        rows = df.to_dict(orient="records")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        con.close()

    log_audit_event(tenant_id, user["email"], user["role"], "DATA_QUERY", {"sql": safe_sql})
    return {"sql": safe_sql, "rows": rows}


@app.delete("/workspace/nuke")
def delete_workspace(owner: dict[str, Any] = Depends(require_roles("owner"))):
    wiped = nuke_workspace(owner["tenant_id"])
    return {"tenant_id": owner["tenant_id"], "wiped": wiped}
