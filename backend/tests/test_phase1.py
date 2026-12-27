import io
import sys
from pathlib import Path
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app  # noqa: E402

client = TestClient(app)


def test_tenant_isolation_pii_and_reconciliation():
    csv_a = "Customer Email,Region,Revenue\nalice@corp.com,North,100\nalice@corp.com,North,100\nbob@corp.com,South,250\n"
    csv_b = "Customer Email,Region,Revenue\nsecret@other.com,West,9999\n"

    res_a = client.post(
        "/data/upload",
        headers={"X-Tenant-ID": "company_a"},
        files={"file": ("sales.csv", io.BytesIO(csv_a.encode()), "text/csv")},
    )
    assert res_a.status_code == 200
    body_a = res_a.json()
    assert "Customer Email" in body_a["pii_masked_columns"]
    assert body_a["reconciliation"]["status"] == "VERIFIED_100_PERCENT"
    assert body_a["reconciliation"]["exact_dupes_removed"] == 1
    assert body_a["reconciliation"]["clean_rows"] == 2

    res_b = client.post(
        "/data/upload",
        headers={"X-Tenant-ID": "company_b"},
        files={"file": ("sales.csv", io.BytesIO(csv_b.encode()), "text/csv")},
    )
    assert res_b.status_code == 200

    # Query Tenant A: must only see Tenant A's 350 revenue, never Tenant B's 9999
    q_a = client.post(
        "/data/query",
        headers={"X-Tenant-ID": "company_a"},
        json={"sql": "SELECT SUM(revenue) AS total_rev FROM clean_data"},
    )
    assert q_a.status_code == 200
    assert q_a.json()["rows"][0]["total_rev"] == 350

    # SQL Guardrail: block DROP and unauthorized table access
    bad_drop = client.post(
        "/data/query",
        headers={"X-Tenant-ID": "company_a"},
        json={"sql": "DROP TABLE clean_data"},
    )
    assert bad_drop.status_code == 400

    bad_table = client.post(
        "/data/query",
        headers={"X-Tenant-ID": "company_a"},
        json={"sql": "SELECT * FROM raw_data"},
    )
    assert bad_table.status_code == 400

    # Cleanup
    assert client.delete("/workspace/nuke", headers={"X-Tenant-ID": "company_a"}).status_code == 200
    assert client.delete("/workspace/nuke", headers={"X-Tenant-ID": "company_b"}).status_code == 200
