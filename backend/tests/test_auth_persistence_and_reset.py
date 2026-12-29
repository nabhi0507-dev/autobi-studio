from fastapi.testclient import TestClient
from app.auth.user_store import SQLiteUserStore
from app.main import app


def test_sqlite_user_store_persists_across_restarts(tmp_path):
    db_file = tmp_path / "test_auth.db"
    store1 = SQLiteUserStore(db_file)
    store1["persist@example.com"] = {
        "email": "persist@example.com",
        "password_hash": "hashed_pw",
        "tenant_id": "ind_123456",
        "role": "owner",
        "account_type": "individual",
        "full_name": "Persist User",
    }

    # Simulate server restart by opening a fresh store on the same DB file
    store2 = SQLiteUserStore(db_file)
    assert "persist@example.com" in store2
    assert store2["persist@example.com"]["tenant_id"] == "ind_123456"


def test_forgot_and_reset_password_flow():
    client = TestClient(app)
    email = "reset_flow_user@example.com"

    client.post(
        "/auth/register",
        json={
            "email": email,
            "password": "OldPassword123",
            "account_type": "individual",
            "full_name": "Reset Tester",
        },
    )

    fp_res = client.post("/auth/forgot-password", json={"email": email})
    assert fp_res.status_code == 200
    token = fp_res.json()["demo_reset_token"]

    rp_res = client.post(
        "/auth/reset-password",
        json={"email": email, "reset_token": token, "new_password": "NewPassword456"},
    )
    assert rp_res.status_code == 200

    # Old password fails, new password succeeds
    old_login = client.post("/auth/login", json={"email": email, "password": "OldPassword123"})
    assert old_login.status_code == 401

    new_login = client.post("/auth/login", json={"email": email, "password": "NewPassword456"})
    assert new_login.status_code == 200
