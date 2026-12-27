import io
import sys
from pathlib import Path
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app  # noqa: E402
from app.auth.jwt_handler import ACTIVE_SESSIONS, USERS_DB  # noqa: E402
from app.data_engine.workspace_manager import BASE_WORKSPACES  # noqa: E402

client = TestClient(app)


def test_jwt_rbac_audit_and_auto_wipe_on_logout():
    USERS_DB.clear()
    ACTIVE_SESSIONS.clear()

    # 1. Unauthenticated request must be blocked (401)
    assert client.get("/dashboard/load").status_code == 401

    # 2. Register Owner & login with auto_wipe_on_logout=True
    assert client.post(
        "/auth/register",
        json={"email": "ceo@acme.com", "password": "StrongPassword1!", "tenant_id": "acme_corp"},
    ).status_code == 200

    login_owner = client.post(
        "/auth/login",
        json={"email": "ceo@acme.com", "password": "StrongPassword1!", "auto_wipe_on_logout": True},
    )
    assert login_owner.status_code == 200
    owner_hdr = {"Authorization": f"Bearer {login_owner.json()['access_token']}"}

    # 3. Owner invites a Viewer and an Analyst
    assert client.post(
        "/auth/invite",
        headers=owner_hdr,
        json={"email": "viewer@acme.com", "password": "ViewPass1!", "role": "viewer"},
    ).status_code == 200

    assert client.post(
        "/auth/invite",
        headers=owner_hdr,
        json={"email": "analyst@acme.com", "password": "AnalPass1!", "role": "analyst"},
    ).status_code == 200

    viewer_token = client.post(
        "/auth/login", json={"email": "viewer@acme.com", "password": "ViewPass1!"}
    ).json()["access_token"]
    viewer_hdr = {"Authorization": f"Bearer {viewer_token}"}

    analyst_token = client.post(
        "/auth/login", json={"email": "analyst@acme.com", "password": "AnalPass1!"}
    ).json()["access_token"]
    analyst_hdr = {"Authorization": f"Bearer {analyst_token}"}

    # 4. RBAC Checks: Viewer cannot upload or query; Analyst cannot nuke or view audit logs
    csv_bytes = b"Region,Revenue\nNorth,100\n"
    assert client.post(
        "/data/upload",
        headers=viewer_hdr,
        files={"file": ("data.csv", io.BytesIO(csv_bytes), "text/csv")},
    ).status_code == 403

    assert client.delete("/workspace/nuke", headers=analyst_hdr).status_code == 403
    assert client.get("/audit/logs", headers=analyst_hdr).status_code == 403

    # 5. Owner uploads data & checks append-only Audit Trail
    assert client.post(
        "/data/upload",
        headers=owner_hdr,
        files={"file": ("data.csv", io.BytesIO(csv_bytes), "text/csv")},
    ).status_code == 200

    audit_res = client.get("/audit/logs", headers=owner_hdr)
    assert audit_res.status_code == 200
    actions = [log["action"] for log in audit_res.json()["logs"]]
    assert "DATA_UPLOAD" in actions
    assert "INVITE_USER" in actions
    assert "LOGIN" in actions

    # 6. Auto-Wipe on Logout: wipes workspace AND revokes token
    logout_res = client.post("/auth/logout", headers=owner_hdr)
    assert logout_res.status_code == 200
    assert logout_res.json()["workspace_auto_wiped"] is True
    assert not (BASE_WORKSPACES / "acme_corp").exists()

    # Reusing logged-out token must fail (401)
    assert client.get("/audit/logs", headers=owner_hdr).status_code == 401
