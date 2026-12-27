import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.data_engine.workspace_manager import get_sandboxed_connection


def _ensure_audit_table(con) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_logs (
            event_id VARCHAR PRIMARY KEY,
            timestamp VARCHAR,
            user_email VARCHAR,
            role VARCHAR,
            action VARCHAR,
            details_json VARCHAR
        )
        """
    )


def log_audit_event(
    tenant_id: str,
    user_email: str,
    role: str,
    action: str,
    details: dict[str, Any] | None = None,
) -> None:
    con = get_sandboxed_connection(tenant_id, read_only=False)
    try:
        _ensure_audit_table(con)
        con.execute(
            """
            INSERT INTO audit_logs (event_id, timestamp, user_email, role, action, details_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                str(uuid.uuid4()),
                datetime.now(timezone.utc).isoformat(),
                user_email,
                role,
                action,
                json.dumps(details or {}),
            ],
        )
    finally:
        con.close()


def get_audit_logs(tenant_id: str, limit: int = 100) -> list[dict[str, Any]]:
    con = get_sandboxed_connection(tenant_id, read_only=False)
    try:
        _ensure_audit_table(con)
        rows = con.execute(
            """
            SELECT event_id, timestamp, user_email, role, action, details_json
            FROM audit_logs
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            [int(limit)],
        ).fetchall()
        return [
            {
                "event_id": r[0],
                "timestamp": r[1],
                "user_email": r[2],
                "role": r[3],
                "action": r[4],
                "details": json.loads(r[5]),
            }
            for r in rows
        ]
    finally:
        con.close()
