from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.agents.graph import build_bi_graph
from app.auth.rbac import require_roles
from app.data_engine.dashboard_store import load_dashboards, save_dashboard
from app.data_engine.profiler import get_schema_metadata
from app.data_engine.query_builder import build_and_run_visual
from app.security.audit_logger import log_audit_event
from app.security.rate_limiter import rate_limit

router = APIRouter(prefix="/dashboard", tags=["Dashboard & AI Studio"])


class VisualBuildRequest(BaseModel):
    chart_type: str = "bar"
    x_col: Optional[str] = None
    y_col: str
    aggregation: str = "SUM"
    filters: Optional[dict[str, list[Any]]] = None
    limit: int = 100
    table_name: str = "clean_data"


class SaveDashboardRequest(BaseModel):
    dashboard_id: Optional[str] = None
    page_name: str = "Executive Overview"
    title: str
    widgets: list[dict[str, Any]]


class PromptDashboardRequest(BaseModel):
    prompt: str


@router.get("/schema")
def get_tenant_schema(
    user: dict[str, Any] = Depends(require_roles("owner", "analyst")),
):
    try:
        return get_schema_metadata(user["tenant_id"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/build-visual")
def build_manual_visual(
    req: VisualBuildRequest,
    user: dict[str, Any] = Depends(require_roles("owner", "analyst")),
):
    try:
        res = build_and_run_visual(
            tenant_id=user["tenant_id"],
            chart_type=req.chart_type,
            x_col=req.x_col,
            y_col=req.y_col,
            aggregation=req.aggregation,
            filters=req.filters,
            limit=req.limit,
            table_name=req.table_name,
        )
        log_audit_event(
            user["tenant_id"],
            user["email"],
            user["role"],
            "BUILD_VISUAL",
            {"chart_type": req.chart_type, "sql": res["sql"]},
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}") from exc


@router.post("/save")
def save_tenant_dashboard(
    req: SaveDashboardRequest,
    owner: dict[str, Any] = Depends(require_roles("owner")),
):
    saved = save_dashboard(
        tenant_id=owner["tenant_id"],
        page_name=req.page_name,
        title=req.title,
        widgets=req.widgets,
        dashboard_id=req.dashboard_id,
    )
    log_audit_event(
        owner["tenant_id"],
        owner["email"],
        owner["role"],
        "SAVE_DASHBOARD",
        {"dashboard_id": saved["dashboard_id"], "title": req.title},
    )
    return saved


@router.get("/load")
def load_tenant_dashboards(
    user: dict[str, Any] = Depends(require_roles("owner", "analyst", "viewer")),
):
    return {"tenant_id": user["tenant_id"], "dashboards": load_dashboards(user["tenant_id"])}


@router.post("/prompt", dependencies=[Depends(rate_limit(15, 60, "ai_prompt"))])
def prompt_to_dashboard(
    req: PromptDashboardRequest,
    user: dict[str, Any] = Depends(require_roles("owner", "analyst")),
):
    try:
        schema = get_schema_metadata(user["tenant_id"])
        graph = build_bi_graph()
        result = graph.invoke(
            {
                "tenant_id": user["tenant_id"],
                "schema_metadata": schema,
                "user_prompt": req.prompt,
                "generated_sql": None,
                "sql_error": None,
                "retry_count": 0,
                "rows": None,
                "plotly_spec": None,
                "executive_summary": None,
            }
        )
        if result.get("sql_error"):
            raise HTTPException(status_code=400, detail=f"Agent SQL failed: {result['sql_error']}")
        log_audit_event(
            user["tenant_id"],
            user["email"],
            user["role"],
            "AI_PROMPT_DASHBOARD",
            {"prompt": req.prompt, "sql": result["generated_sql"]},
        )
        return {
            "sql": result["generated_sql"],
            "plotly_spec": result["plotly_spec"],
            "executive_summary": result["executive_summary"],
            "data": result["rows"],
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
