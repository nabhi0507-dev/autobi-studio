from typing import Any
from app.data_engine.workspace_manager import get_sandboxed_connection

_INTERNAL_TABLES = {"raw_data", "quarantine_rows"}


def _profile_single_table(con, table_name: str) -> dict[str, Any]:
    cols_info = con.execute(f'DESCRIBE "{table_name}"').fetchall()
    row_count = con.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]

    columns = []
    for col_name, col_type, *_ in cols_info:
        stats = con.execute(
            f'SELECT COUNT(*) - COUNT("{col_name}") AS nulls, COUNT(DISTINCT "{col_name}") AS distincts FROM "{table_name}"'
        ).fetchone()
        col_meta: dict[str, Any] = {
            "name": col_name,
            "type": col_type,
            "null_count": int(stats[0]),
            "distinct_count": int(stats[1]),
        }
        if any(t in col_type.upper() for t in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "BIGINT")):
            num_stats = con.execute(
                f'SELECT MIN("{col_name}"), MAX("{col_name}"), AVG("{col_name}") FROM "{table_name}"'
            ).fetchone()
            col_meta["min"] = float(num_stats[0]) if num_stats[0] is not None else None
            col_meta["max"] = float(num_stats[1]) if num_stats[1] is not None else None
            col_meta["avg"] = round(float(num_stats[2]), 4) if num_stats[2] is not None else None
        columns.append(col_meta)

    return {"table": table_name, "row_count": int(row_count), "columns": columns}


def _detect_relationships(tables_meta: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """Auto-detect likely JOIN keys across named user tables (excluding clean_data alias)."""
    named_tables = [t for t in tables_meta.keys() if t != "clean_data"]
    relationships: list[dict[str, str]] = []

    for i in range(len(named_tables)):
        t1 = named_tables[i]
        cols1 = {c["name"] for c in tables_meta[t1]["columns"]}
        for j in range(i + 1, len(named_tables)):
            t2 = named_tables[j]
            cols2 = {c["name"] for c in tables_meta[t2]["columns"]}
            shared = sorted(cols1.intersection(cols2))
            for col in shared:
                relationships.append(
                    {
                        "left_table": t1,
                        "right_table": t2,
                        "join_column": col,
                        "suggested_join": f'"{t1}"."{col}" = "{t2}"."{col}"',
                    }
                )
    return relationships


def get_schema_metadata(tenant_id: str, table_name: str = "clean_data") -> dict[str, Any]:
    """Extracts schema-only metadata for all workspace tables + relationships. ZERO raw rows leave DuckDB."""
    con = get_sandboxed_connection(tenant_id, read_only=True)
    try:
        all_tables = [
            row[0]
            for row in con.execute("SHOW TABLES").fetchall()
            if row[0] not in _INTERNAL_TABLES
        ]
        if not all_tables:
            raise ValueError("No datasets uploaded in this workspace yet.")

        tables_meta = {t: _profile_single_table(con, t) for t in all_tables}
        active_table = table_name if table_name in tables_meta else ("clean_data" if "clean_data" in tables_meta else all_tables[0])
        active_meta = tables_meta[active_table]

        return {
            "table": active_table,
            "row_count": active_meta["row_count"],
            "columns": active_meta["columns"],
            "tables": tables_meta,
            "relationships": _detect_relationships(tables_meta),
        }
    finally:
        con.close()
