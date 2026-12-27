from typing import Any
from app.data_engine.workspace_manager import get_sandboxed_connection


def get_schema_metadata(tenant_id: str) -> dict[str, Any]:
    """Extracts schema-only metadata and safe summary stats. ZERO raw rows leave DuckDB."""
    con = get_sandboxed_connection(tenant_id, read_only=True)
    try:
        cols_info = con.execute("DESCRIBE clean_data").fetchall()
        row_count = con.execute("SELECT COUNT(*) FROM clean_data").fetchone()[0]

        columns = []
        for col_name, col_type, *_ in cols_info:
            stats = con.execute(
                f'SELECT COUNT(*) - COUNT("{col_name}") AS nulls, COUNT(DISTINCT "{col_name}") AS distincts FROM clean_data'
            ).fetchone()
            col_meta: dict[str, Any] = {
                "name": col_name,
                "type": col_type,
                "null_count": int(stats[0]),
                "distinct_count": int(stats[1]),
            }
            if any(t in col_type.upper() for t in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "BIGINT")):
                num_stats = con.execute(
                    f'SELECT MIN("{col_name}"), MAX("{col_name}"), AVG("{col_name}") FROM clean_data'
                ).fetchone()
                col_meta["min"] = float(num_stats[0]) if num_stats[0] is not None else None
                col_meta["max"] = float(num_stats[1]) if num_stats[1] is not None else None
                col_meta["avg"] = round(float(num_stats[2]), 4) if num_stats[2] is not None else None
            columns.append(col_meta)

        return {"table": "clean_data", "row_count": int(row_count), "columns": columns}
    finally:
        con.close()
