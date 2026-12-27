import io
from typing import Any
import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel

from app.api.routes_auth import router as auth_router
from app.api.routes_dashboard import router as dashboard_router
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


class QueryRequest(BaseModel):
    sql: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/data/upload")
async def upload_csv(
    file: UploadFile = File(...),
    owner: dict[str, Any] = Depends(require_roles("owner")),
):
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are supported.")

    tenant_id = owner["tenant_id"]
    content = await file.read()
    raw_df = pd.read_csv(io.BytesIO(content))

    masked_df, pii_cols = detect_and_mask_pii(raw_df)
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
        con.execute("CREATE OR REPLACE TABLE quarantine_rows AS SELECT * FROM quarantine_view")
    finally:
        con.close()

    log_audit_event(
        tenant_id,
        owner["email"],
        owner["role"],
        "DATA_UPLOAD",
        {
            "filename": file.filename,
            "pii_masked_columns": pii_cols,
            "reconciliation": reconciliation,
        },
    )

    return {
        "tenant_id": tenant_id,
        "pii_masked_columns": pii_cols,
        "reconciliation": reconciliation,
        "schema_metadata": {
            col: str(dtype) for col, dtype in result["clean_df"].dtypes.items()
        },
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
