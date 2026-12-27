import io
import sys
from pathlib import Path
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app  # noqa: E402
from app.agents.graph import build_bi_graph  # noqa: E402
from app.auth.jwt_handler import ACTIVE_SESSIONS, USERS_DB  # noqa: E402
from app.data_engine.profiler import get_schema_metadata  # noqa: E402

client = TestClient(app)


def _auth_header(email: str, password: str, tenant_id: str) -> dict[str, str]:
    client.post("/auth/register", json={"email": email, "password": password, "tenant_id": tenant_id})
    login = client.post("/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_powerbi_visual_builder_saved_dashboards_and_agent():
    USERS_DB.clear()
    ACTIVE_SESSIONS.clear()

    hdr_a = _auth_header("pbi_a@corp.com", "Pass123!", "pbi_tenant_a")
    hdr_b = _auth_header("pbi_b@other.com", "Pass123!", "pbi_tenant_b")

    csv_data = (
        "Customer Email,Region,Category,Revenue\n"
        "a@corp.com,North,Electronics,500\n"
        "b@corp.com,North,Furniture,300\n"
        "c@corp.com,South,Electronics,700\n"
    )
    assert client.post(
        "/data/upload",
        headers=hdr_a,
        files={"file": ("sales.csv", io.BytesIO(csv_data.encode()), "text/csv")},
    ).status_code == 200

    # 1. Schema-Only Profiler
    schema_res = client.get("/dashboard/schema", headers=hdr_a)
    assert schema_res.status_code == 200
    assert schema_res.json()["row_count"] == 3

    # 2. Power BI No-Code Visual Builder with Slicer Filter
    vis_res = client.post(
        "/dashboard/build-visual",
        headers=hdr_a,
        json={
            "chart_type": "bar",
            "x_col": "region",
            "y_col": "revenue",
            "aggregation": "SUM",
            "filters": {"category": ["Electronics"]},
        },
    )
    assert vis_res.status_code == 200
    rows = vis_res.json()["data"]
    assert rows[0] == {"x_value": "South", "y_value": 700}
    assert rows[1] == {"x_value": "North", "y_value": 500}

    # 3. Tenant-Isolated Saved Dashboards
    assert client.post(
        "/dashboard/save",
        headers=hdr_a,
        json={
            "page_name": "Executive Overview",
            "title": "Q4 Sales Board",
            "widgets": [{"id": "w1", "chart_type": "bar", "x_col": "region", "y_col": "revenue"}],
        },
    ).status_code == 200

    assert len(client.get("/dashboard/load", headers=hdr_a).json()["dashboards"]) == 1
    assert len(client.get("/dashboard/load", headers=hdr_b).json()["dashboards"]) == 0

    # 4. LangGraph Agent Self-Healing Retry Loop
    calls = {"n": 0}

    def mock_planner(schema, prompt, prev_err):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"sql": "DROP TABLE clean_data", "chart_type": "bar", "title": "Bad"}
        return {
            "sql": "SELECT region, SUM(revenue) AS total_rev FROM clean_data GROUP BY region ORDER BY total_rev DESC",
            "chart_type": "bar",
            "title": "Revenue by Region",
            "x_field": "region",
            "y_field": "total_rev",
            "executive_summary": "North leads with 800 in revenue, followed by South at 700.",
        }

    graph = build_bi_graph(planner_fn=mock_planner)
    result = graph.invoke(
        {
            "tenant_id": "pbi_tenant_a",
            "schema_metadata": get_schema_metadata("pbi_tenant_a"),
            "user_prompt": "Revenue by region",
            "generated_sql": None,
            "sql_error": None,
            "retry_count": 0,
            "rows": None,
            "plotly_spec": None,
            "executive_summary": None,
        }
    )
    assert calls["n"] == 2
    assert result["sql_error"] is None
    assert result["rows"][0]["total_rev"] == 800

    # Cleanup
    client.delete("/workspace/nuke", headers=hdr_a)
    client.delete("/workspace/nuke", headers=hdr_b)
