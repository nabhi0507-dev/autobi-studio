import json
import uuid
from datetime import datetime, timezone
from typing import Any
from app.data_engine.workspace_manager import get_sandboxed_connection


def _ensure_table(con) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS saved_dashboards (
            dashboard_id VARCHAR PRIMARY KEY,
            page_name VARCHAR,
            title VARCHAR,
            widgets_json VARCHAR,
            updated_at VARCHAR
        )
        """
    )


def save_dashboard(tenant_id: str, page_name: str, title: str, widgets: list[dict[str, Any]], dashboard_id: str | None = None) -> dict[str, Any]:
    dash_id = dashboard_id or str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    con = get_sandboxed_connection(tenant_id, read_only=False)
    try:
        _ensure_table(con)
        con.execute(
            """
            INSERT OR REPLACE INTO saved_dashboards (dashboard_id, page_name, title, widgets_json, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [dash_id, page_name, title, json.dumps(widgets), now],
        )
        return {"dashboard_id": dash_id, "page_name": page_name, "title": title, "updated_at": now}
    finally:
        con.close()


def load_dashboards(tenant_id: str) -> list[dict[str, Any]]:
    con = get_sandboxed_connection(tenant_id, read_only=False)
    try:
        _ensure_table(con)
        rows = con.execute(
            "SELECT dashboard_id, page_name, title, widgets_json, updated_at FROM saved_dashboards ORDER BY updated_at DESC"
        ).fetchall()
        return [
            {
                "dashboard_id": r[0],
                "page_name": r[1],
                "title": r[2],
                "widgets": json.loads(r[3]),
                "updated_at": r[4],
            }
            for r in rows
        ]
    finally:
        con.close()
