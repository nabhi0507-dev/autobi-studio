from typing import Any, Optional
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.agents.graph import build_bi_graph
from app.data_engine.dashboard_store import load_dashboards, save_dashboard
from app.data_engine.profiler import get_schema_metadata
from app.data_engine.query_builder import build_and_run_visual

router = APIRouter(prefix="/dashboard", tags=["Dashboard & AI Studio"])


class VisualBuildRequest(BaseModel):
    chart_type: str = "bar"
    x_col: Optional[str] = None
    y_col: str
    aggregation: str = "SUM"
    filters: Optional[dict[str, list[Any]]] = None
    limit: int = 100


class SaveDashboardRequest(BaseModel):
    dashboard_id: Optional[str] = None
    page_name: str = "Executive Overview"
    title: str
    widgets: list[dict[str, Any]]


class PromptDashboardRequest(BaseModel):
    prompt: str


@router.get("/schema")
def get_tenant_schema(x_tenant_id: str = Header(...)):
    try:
        return get_schema_metadata(x_tenant_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/build-visual")
def build_manual_visual(req: VisualBuildRequest, x_tenant_id: str = Header(...)):
    try:
        return build_and_run_visual(
            tenant_id=x_tenant_id,
            chart_type=req.chart_type,
            x_col=req.x_col,
            y_col=req.y_col,
            aggregation=req.aggregation,
            filters=req.filters,
            limit=req.limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/save")
def save_tenant_dashboard(req: SaveDashboardRequest, x_tenant_id: str = Header(...)):
    return save_dashboard(
        tenant_id=x_tenant_id,
        page_name=req.page_name,
        title=req.title,
        widgets=req.widgets,
        dashboard_id=req.dashboard_id,
    )


@router.get("/load")
def load_tenant_dashboards(x_tenant_id: str = Header(...)):
    return {"tenant_id": x_tenant_id, "dashboards": load_dashboards(x_tenant_id)}


@router.post("/prompt")
def prompt_to_dashboard(req: PromptDashboardRequest, x_tenant_id: str = Header(...)):
    try:
        schema = get_schema_metadata(x_tenant_id)
        graph = build_bi_graph()
        result = graph.invoke(
            {
                "tenant_id": x_tenant_id,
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
