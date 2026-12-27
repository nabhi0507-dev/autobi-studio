from typing import Any
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.auth.jwt_handler import (
    USERS_DB,
    create_session_token,
    hash_password,
    revoke_all_user_sessions,
    revoke_session,
    verify_password,
)
from app.auth.rbac import get_current_user, require_roles
from app.data_engine.workspace_manager import nuke_workspace
from app.security.audit_logger import get_audit_logs, log_audit_event

router = APIRouter(tags=["Auth & Audit"])


class RegisterRequest(BaseModel):
    email: str
    password: str
    tenant_id: str


class InviteUserRequest(BaseModel):
    email: str
    password: str
    role: str  # "analyst" or "viewer"


class LoginRequest(BaseModel):
    email: str
    password: str
    auto_wipe_on_logout: bool = False


@router.post("/auth/register")
def register_owner(req: RegisterRequest):
    email = req.email.strip().lower()
    if email in USERS_DB:
        raise HTTPException(status_code=400, detail="User already exists.")

    USERS_DB[email] = {
        "email": email,
        "password_hash": hash_password(req.password),
        "tenant_id": req.tenant_id,
        "role": "owner",
    }
    return {"email": email, "tenant_id": req.tenant_id, "role": "owner"}


@router.post("/auth/invite")
def invite_member(
    req: InviteUserRequest,
    owner: dict[str, Any] = Depends(require_roles("owner")),
):
    role = req.role.strip().lower()
    if role not in {"analyst", "viewer"}:
        raise HTTPException(status_code=400, detail="Invited role must be 'analyst' or 'viewer'.")

    email = req.email.strip().lower()
    if email in USERS_DB:
        raise HTTPException(status_code=400, detail="User already exists.")

    USERS_DB[email] = {
        "email": email,
        "password_hash": hash_password(req.password),
        "tenant_id": owner["tenant_id"],
        "role": role,
    }
    log_audit_event(
        owner["tenant_id"],
        owner["email"],
        owner["role"],
        "INVITE_USER",
        {"invited_email": email, "invited_role": role},
    )
    return {"email": email, "tenant_id": owner["tenant_id"], "role": role}


@router.post("/auth/login")
def login(req: LoginRequest):
    email = req.email.strip().lower()
    user = USERS_DB.get(email)
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token, session_id = create_session_token(
        email=user["email"],
        tenant_id=user["tenant_id"],
        role=user["role"],
        auto_wipe_on_logout=req.auto_wipe_on_logout,
    )
    log_audit_event(
        user["tenant_id"],
        user["email"],
        user["role"],
        "LOGIN",
        {"auto_wipe_on_logout": req.auto_wipe_on_logout},
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "tenant_id": user["tenant_id"],
        "role": user["role"],
        "session_id": session_id,
    }


@router.post("/auth/logout")
def logout(user: dict[str, Any] = Depends(get_current_user)):
    session_meta = revoke_session(user["session_id"])
    wiped = False
    if session_meta and session_meta.get("auto_wipe_on_logout") and user["role"] == "owner":
        wiped = nuke_workspace(user["tenant_id"])
    else:
        log_audit_event(user["tenant_id"], user["email"], user["role"], "LOGOUT")
    return {"status": "logged_out", "workspace_auto_wiped": wiped}


@router.post("/auth/revoke-all")
def revoke_all(user: dict[str, Any] = Depends(get_current_user)):
    count = revoke_all_user_sessions(user["email"])
    log_audit_event(
        user["tenant_id"],
        user["email"],
        user["role"],
        "REVOKE_ALL_SESSIONS",
        {"revoked_count": count},
    )
    return {"status": "all_sessions_revoked", "revoked_count": count}


@router.get("/audit/logs")
def read_audit_logs(
    limit: int = 100,
    owner: dict[str, Any] = Depends(require_roles("owner")),
):
    return {
        "tenant_id": owner["tenant_id"],
        "logs": get_audit_logs(owner["tenant_id"], limit=limit),
    }
