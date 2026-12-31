import math
from typing import Any, Optional
import pandas as pd

from app.data_engine.profiler import get_schema_metadata
from app.data_engine.workspace_manager import get_sandboxed_connection
from app.security.sql_guardrail import validate_readonly_sql

ALLOWED_AGGS = {"SUM", "AVG", "COUNT", "MIN", "MAX"}
ALLOWED_CHARTS = {"bar", "line", "pie", "scatter", "kpi", "table"}


def _json_safe(val: Any) -> Any:
    """Convert any Pandas/NumPy/NaN/Inf value into a strictly JSON-safe Python primitive."""
    if val is None:
        return None
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return int(val)
    if isinstance(val, float):
        return float(val) if math.isfinite(val) else None
    if hasattr(val, "item"):
        return _json_safe(val.item())
    return str(val)


def build_and_run_visual(
    tenant_id: str,
    chart_type: str,
    x_col: Optional[str],
    y_col: str,
    aggregation: str = "SUM",
    filters: Optional[dict[str, list[Any]]] = None,
    limit: int = 100,
    table_name: str = "clean_data",
) -> dict[str, Any]:
    chart = chart_type.lower()
    agg = aggregation.upper()
    if chart not in ALLOWED_CHARTS:
        raise ValueError(f"Unsupported chart_type: {chart_type}")
    if agg not in ALLOWED_AGGS:
        raise ValueError(f"Unsupported aggregation: {aggregation}")

    schema = get_schema_metadata(tenant_id, table_name=table_name)
    valid_tables = set(schema.get("tables", {}).keys())
    target_table = table_name if table_name in valid_tables else schema["table"]
    valid_cols = {c["name"] for c in schema["tables"][target_table]["columns"]}

    if y_col not in valid_cols:
        raise ValueError(f"Invalid y_col: {y_col}")
    if x_col and x_col not in valid_cols:
        raise ValueError(f"Invalid x_col: {x_col}")

    # Automatically filter out NULLs on active axes + apply user slicers
    where_clauses = [f'"{y_col}" IS NOT NULL']
    if x_col and chart != "kpi":
        where_clauses.append(f'"{x_col}" IS NOT NULL')

    if filters:
        for col, values in filters.items():
            if col not in valid_cols:
                raise ValueError(f"Invalid filter column: {col}")
            if not values:
                continue
            escaped = ", ".join(
                f"'{str(v).replace(chr(39), chr(39)*2)}'" if isinstance(v, str) else str(v)
                for v in values
            )
            where_clauses.append(f'"{col}" IN ({escaped})')

    where_sql = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    if chart == "kpi" or not x_col:
        raw_sql = f'SELECT {agg}("{y_col}") AS metric_value FROM "{target_table}"{where_sql}'
    else:
        raw_sql = (
            f'SELECT "{x_col}" AS x_value, {agg}("{y_col}") AS y_value '
            f'FROM "{target_table}"{where_sql} GROUP BY "{x_col}" '
            f'ORDER BY y_value DESC NULLS LAST LIMIT {int(limit)}'
        )

    safe_sql = validate_readonly_sql(raw_sql, allowed_tables=valid_tables)
    con = get_sandboxed_connection(tenant_id, read_only=True)
    try:
        df = con.execute(safe_sql).df()
    finally:
        con.close()

    rows = [
        {str(k): _json_safe(v) for k, v in rec.items()}
        for rec in df.to_dict(orient="records")
    ]

    return {
        "table_name": target_table,
        "chart_type": chart,
        "sql": safe_sql,
        "data": rows,
        "plotly_spec": {
            "type": chart,
            "x_field": "x_value" if (x_col and chart != "kpi") else None,
            "y_field": "y_value" if (x_col and chart != "kpi") else "metric_value",
            "title": f"{agg}({y_col})" + (f" by {x_col}" if (x_col and chart != "kpi") else ""),
        },
    }
