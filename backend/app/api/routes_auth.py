import hashlib
import re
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
from app.security.rate_limiter import rate_limit

router = APIRouter(tags=["Auth & Audit"])


class RegisterRequest(BaseModel):
    email: str
    password: str
    tenant_id: str | None = None
    account_type: str = "organization"  # "individual" or "organization"
    full_name: str | None = None


class InviteUserRequest(BaseModel):
    email: str
    password: str
    role: str  # "analyst" or "viewer"


class LoginRequest(BaseModel):
    email: str
    password: str
    auto_wipe_on_logout: bool = False


@router.post("/auth/register", dependencies=[Depends(rate_limit(15, 60, "register"))])
def register_owner(req: RegisterRequest):
    email = req.email.strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(req.password) < 4:
        raise HTTPException(status_code=400, detail="Password must be at least 4 characters.")
    if email in USERS_DB:
        raise HTTPException(status_code=400, detail="User already exists.")

    account_type = (req.account_type or "organization").strip().lower()
    if account_type not in {"individual", "organization"}:
        raise HTTPException(status_code=400, detail="account_type must be 'individual' or 'organization'.")

    if account_type == "individual":
        digest = hashlib.sha256(email.encode("utf-8")).hexdigest()[:12]
        tenant_id = f"ind_{digest}"
    else:
        raw_tenant = (req.tenant_id or "").strip().lower()
        tenant_id = re.sub(r"[^a-z0-9_-]+", "_", raw_tenant).strip("_")
        if not tenant_id:
            raise HTTPException(
                status_code=400,
                detail="Company Workspace ID is required for organization accounts.",
            )

    full_name = (req.full_name or "").strip()

    USERS_DB[email] = {
        "email": email,
        "password_hash": hash_password(req.password),
        "tenant_id": tenant_id,
        "role": "owner",
        "account_type": account_type,
        "full_name": full_name,
    }
    return {
        "email": email,
        "tenant_id": tenant_id,
        "role": "owner",
        "account_type": account_type,
        "full_name": full_name,
    }


@router.post("/auth/invite")
def invite_member(
    req: InviteUserRequest,
    owner: dict[str, Any] = Depends(require_roles("owner")),
):
    owner_record = USERS_DB.get(owner["email"], {})
    if owner_record.get("account_type") == "individual":
        raise HTTPException(
            status_code=403,
            detail="Individual accounts cannot invite team members. Create an Organization workspace to collaborate.",
        )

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
        "account_type": "organization",
        "full_name": "",
    }
    log_audit_event(
        owner["tenant_id"],
        owner["email"],
        owner["role"],
        "INVITE_USER",
        {"invited_email": email, "invited_role": role},
    )
    return {"email": email, "tenant_id": owner["tenant_id"], "role": role}


@router.post("/auth/login", dependencies=[Depends(rate_limit(20, 60, "login"))])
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
        "account_type": user.get("account_type", "organization"),
        "full_name": user.get("full_name", ""),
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


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    email: str
    reset_token: str
    new_password: str


@router.post("/auth/forgot-password", dependencies=[Depends(rate_limit(10, 60, "forgot_password"))])
def forgot_password(req: ForgotPasswordRequest):
    email = req.email.strip().lower()
    if email not in USERS_DB:
        return {
            "status": "ok",
            "message": "If an account exists for that email, a password reset token has been generated.",
        }

    token = USERS_DB.create_reset_token(email, ttl_seconds=900)
    user = USERS_DB[email]
    log_audit_event(user["tenant_id"], email, user["role"], "PASSWORD_RESET_REQUESTED")
    return {
        "status": "ok",
        "message": "Password reset token generated (valid for 15 minutes).",
        "demo_reset_token": token,
    }


@router.post("/auth/reset-password", dependencies=[Depends(rate_limit(10, 60, "reset_password"))])
def reset_password(req: ResetPasswordRequest):
    email = req.email.strip().lower()
    if len(req.new_password) < 4:
        raise HTTPException(status_code=400, detail="New password must be at least 4 characters.")
    if email not in USERS_DB or not USERS_DB.verify_and_consume_reset_token(email, req.reset_token):
        raise HTTPException(status_code=400, detail="Invalid or expired reset token.")

    user = USERS_DB[email]
    user["password_hash"] = hash_password(req.new_password)
    USERS_DB[email] = user
    revoke_all_user_sessions(email)
    log_audit_event(user["tenant_id"], email, user["role"], "PASSWORD_RESET_COMPLETED")
    return {"status": "password_updated", "message": "Password updated. Please sign in with your new password."}
