import pandas as pd
import json
import os
from typing import Any, Callable, Optional
from dotenv import load_dotenv
from google import genai
from langgraph.graph import END, StateGraph

from app.agents.state import AutoBIState
from app.data_engine.workspace_manager import get_sandboxed_connection
from app.security.sql_guardrail import validate_readonly_sql

load_dotenv()


def _default_gemini_planner(schema_metadata: dict[str, Any], user_prompt: str, previous_error: Optional[str]) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set in environment/.env.")

    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    client = genai.Client(api_key=api_key)

    error_hint = f"\nPrevious SQL failed with error: {previous_error}. Fix it." if previous_error else ""
    prompt = f"""You are a strict DuckDB BI SQL & Plotly generator.
You ONLY have schema metadata (zero raw rows).
Available tables are listed in `schema_metadata["tables"]` (with `clean_data` as the latest uploaded table).
Detected cross-table JOIN keys are listed in `schema_metadata["relationships"]`.
Return ONLY valid JSON with keys: "sql", "chart_type" (bar|line|pie|scatter|kpi|table), "title", "x_field", "y_field", "executive_summary".
Rules:
- Single read-only SELECT statement against one or more tables in `schema_metadata["tables"]`.
- When the user asks a question spanning multiple tables, use explicit SQL JOINs on the matching columns from `relationships`.
- Always qualify column names with table aliases when joining, and use exact column names from schema_metadata.
- "x_field" and "y_field" MUST exactly match the output column names/aliases in your SELECT clause (never include table prefixes like "t.col" in x_field/y_field).
- Use ORDER BY ... DESC NULLS LAST when sorting descending.

Schema Metadata:
{json.dumps(schema_metadata)}

User Request:
{user_prompt}{error_hint}
"""
    response = client.models.generate_content(model=model_name, contents=prompt)
    text = response.text.strip()
    if text.startswith("```"):
        text = text.strip("`").replace("json", "", 1).strip()
    return json.loads(text)


def build_bi_graph(planner_fn: Callable = _default_gemini_planner):
    def generate_node(state: AutoBIState) -> dict[str, Any]:
        plan = planner_fn(
            state["schema_metadata"],
            state["user_prompt"],
            state.get("sql_error"),
        )
        return {
            "generated_sql": plan["sql"],
            "plotly_spec": {
                "type": plan.get("chart_type", "bar"),
                "title": plan.get("title", "AI Generated Visual"),
                "x_field": plan.get("x_field"),
                "y_field": plan.get("y_field"),
            },
            "executive_summary": plan.get("executive_summary", ""),
            "sql_error": None,
        }

    def execute_node(state: AutoBIState) -> dict[str, Any]:
        try:
            allowed = set(state.get("schema_metadata", {}).get("tables", {}).keys()) or {"clean_data"}
            safe_sql = validate_readonly_sql(state["generated_sql"] or "", allowed_tables=allowed)
            con = get_sandboxed_connection(state["tenant_id"], read_only=True)
            try:
                df = con.execute(safe_sql).df()
                df = df.astype(object).where(pd.notna(df), None)
                cols = list(df.columns)
                lower_map = {c.lower(): c for c in cols}
                spec = dict(state.get("plotly_spec") or {})

                def _match_col(field: Optional[str]) -> Optional[str]:
                    if not field:
                        return None
                    if field in cols:
                        return field
                    stripped = field.split(".")[-1].strip('"`')
                    return lower_map.get(stripped.lower())

                matched_x = _match_col(spec.get("x_field"))
                matched_y = _match_col(spec.get("y_field"))
                num_cols = df.select_dtypes(include=["number"]).columns.tolist()
                non_num_cols = [c for c in cols if c not in num_cols]

                if not matched_y and cols:
                    matched_y = num_cols[0] if num_cols else cols[-1]
                if spec.get("type") != "kpi" and not matched_x and len(cols) >= 2:
                    matched_x = non_num_cols[0] if non_num_cols else cols[0]

                spec["x_field"] = matched_x
                spec["y_field"] = matched_y

                return {
                    "generated_sql": safe_sql,
                    "plotly_spec": spec,
                    "rows": df.to_dict(orient="records"),
                    "sql_error": None,
                }
            finally:
                con.close()
        except Exception as exc:
            return {
                "sql_error": str(exc),
                "retry_count": state.get("retry_count", 0) + 1,
            }

    def should_retry(state: AutoBIState) -> str:
        if state.get("sql_error") and state.get("retry_count", 0) <= 2:
            return "generate"
        return END

    workflow = StateGraph(AutoBIState)
    workflow.add_node("generate", generate_node)
    workflow.add_node("execute", execute_node)
    workflow.set_entry_point("generate")
    workflow.add_edge("generate", "execute")
    workflow.add_conditional_edges("execute", should_retry, {"generate": "generate", END: END})
    return workflow.compile()
