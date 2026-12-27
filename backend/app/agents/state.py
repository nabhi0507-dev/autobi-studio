from typing import Any, Optional, TypedDict


class AutoBIState(TypedDict):
    tenant_id: str
    schema_metadata: dict[str, Any]
    user_prompt: str
    generated_sql: Optional[str]
    sql_error: Optional[str]
    retry_count: int
    rows: Optional[list[dict[str, Any]]]
    plotly_spec: Optional[dict[str, Any]]
    executive_summary: Optional[str]
