import io
import pandas as pd
from fastapi.testclient import TestClient
from app.main import app


def _auth_headers(client: TestClient, email: str, tenant_id: str) -> dict[str, str]:
    client.post(
        "/auth/register",
        json={"email": email, "password": "TestPassword123", "tenant_id": tenant_id, "account_type": "organization"},
    )
    login = client.post("/auth/login", json={"email": email, "password": "TestPassword123"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_excel_multisheet_upload_creates_multiple_tables():
    client = TestClient(app)
    headers = _auth_headers(client, "excel_owner@example.com", "excel_corp")

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame({"region": ["North", "South"], "sales": [100, 200]}).to_excel(writer, sheet_name="Sales", index=False)
        pd.DataFrame({"region": ["North", "South"], "manager": ["Alice", "Bob"]}).to_excel(writer, sheet_name="Managers", index=False)
    buf.seek(0)

    res = client.post(
        "/data/upload",
        headers=headers,
        files={"file": ("quarterly.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200
    body = res.json()
    table_names = {t["table_name"] for t in body["tables_ingested"]}
    assert {"sales", "managers"}.issubset(table_names)


def test_load_sample_workspace_creates_joinable_tables():
    client = TestClient(app)
    headers = _auth_headers(client, "sample_owner@example.com", "sample_corp")

    res = client.post("/data/load-sample", headers=headers)
    assert res.status_code == 200
    body = res.json()
    table_names = {t["table_name"] for t in body["tables_ingested"]}
    assert table_names == {"sample_customers", "sample_orders"}

    schema_res = client.get("/dashboard/schema", headers=headers)
    assert schema_res.status_code == 200
    tables = schema_res.json().get("tables", {})
    assert "sample_customers" in tables
    assert "sample_orders" in tables
