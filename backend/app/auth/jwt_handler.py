from app.auth.user_store import create_user_store
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from dotenv import load_dotenv

load_dotenv()

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-only-change-in-production-secret-key")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "30"))

# In-memory auth & session store for local MVP (swap with Postgres + Redis in prod)
USERS_DB = create_user_store()
ACTIVE_SESSIONS: dict[str, dict[str, Any]] = {}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))


def create_session_token(
    email: str,
    tenant_id: str,
    role: str,
    auto_wipe_on_logout: bool = False,
) -> tuple[str, str]:
    session_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=JWT_EXPIRE_MINUTES)

    ACTIVE_SESSIONS[session_id] = {
        "email": email,
        "tenant_id": tenant_id,
        "role": role,
        "auto_wipe_on_logout": auto_wipe_on_logout,
        "created_at": now.isoformat(),
    }

    payload = {
        "sub": email,
        "tenant_id": tenant_id,
        "role": role,
        "sid": session_id,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, session_id


def decode_and_verify_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("Token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError("Invalid authentication token.") from exc

    sid = payload.get("sid")
    if not sid or sid not in ACTIVE_SESSIONS:
        raise ValueError("Session has been revoked or logged out.")

    return payload


def revoke_session(session_id: str) -> dict[str, Any] | None:
    return ACTIVE_SESSIONS.pop(session_id, None)


def revoke_all_user_sessions(email: str) -> int:
    to_remove = [sid for sid, meta in ACTIVE_SESSIONS.items() if meta["email"] == email]
    for sid in to_remove:
        ACTIVE_SESSIONS.pop(sid, None)
    return len(to_remove)
