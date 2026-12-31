import hashlib
import os
import secrets
import sqlite3
import time
from collections.abc import Iterator, MutableMapping
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "auth.db"


class SQLiteUserStore(MutableMapping[str, dict[str, Any]]):
    """Persistent SQLite-backed user store with a standard dict interface."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or os.getenv("AUTH_DB_PATH", str(DEFAULT_DB_PATH)))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    email TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    account_type TEXT NOT NULL DEFAULT 'organization',
                    full_name TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS password_resets (
                    email TEXT NOT NULL,
                    token_hash TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0
                )
                """
            )

    def __getitem__(self, email: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None:
            raise KeyError(email)
        return dict(row)

    def __setitem__(self, email: str, user: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users (email, password_hash, tenant_id, role, account_type, full_name)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    password_hash = excluded.password_hash,
                    tenant_id = excluded.tenant_id,
                    role = excluded.role,
                    account_type = excluded.account_type,
                    full_name = excluded.full_name
                """,
                (
                    email,
                    user["password_hash"],
                    user["tenant_id"],
                    user["role"],
                    user.get("account_type", "organization"),
                    user.get("full_name", ""),
                ),
            )

    def __delitem__(self, email: str) -> None:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM users WHERE email = ?", (email,))
        if cur.rowcount == 0:
            raise KeyError(email)

    def __iter__(self) -> Iterator[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT email FROM users").fetchall()
        return iter(r["email"] for r in rows)

    def __len__(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
        return int(row["cnt"])

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM users")
            conn.execute("DELETE FROM password_resets")

    def create_reset_token(self, email: str, ttl_seconds: int = 900) -> str:
        raw_token = secrets.token_urlsafe(16)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        expires_at = time.time() + ttl_seconds
        with self._connect() as conn:
            conn.execute("UPDATE password_resets SET used = 1 WHERE email = ?", (email,))
            conn.execute(
                "INSERT INTO password_resets (email, token_hash, expires_at, used) VALUES (?, ?, ?, 0)",
                (email, token_hash, expires_at),
            )
        return raw_token

    def verify_and_consume_reset_token(self, email: str, raw_token: str) -> bool:
        token_hash = hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT rowid FROM password_resets
                WHERE email = ? AND token_hash = ? AND used = 0 AND expires_at >= ?
                ORDER BY rowid DESC LIMIT 1
                """,
                (email, token_hash, now),
            ).fetchone()
            if not row:
                return False
            conn.execute("UPDATE password_resets SET used = 1 WHERE rowid = ?", (row["rowid"],))
        return True


class PostgresUserStore(MutableMapping[str, dict[str, Any]]):
    """Persistent PostgreSQL-backed user store (Neon / Supabase) with a dict interface."""

    def __init__(self, database_url: str) -> None:
        if database_url.startswith("postgres://"):
            database_url = "postgresql://" + database_url[len("postgres://"):]
        self.database_url = database_url
        self._init_db()

    def _connect(self):
        import psycopg2
        from psycopg2.extras import RealDictCursor

        return psycopg2.connect(self.database_url, cursor_factory=RealDictCursor)

    def _init_db(self) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    email TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    account_type TEXT NOT NULL DEFAULT 'organization',
                    full_name TEXT NOT NULL DEFAULT ''
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS password_resets (
                    id SERIAL PRIMARY KEY,
                    email TEXT NOT NULL,
                    token_hash TEXT NOT NULL,
                    expires_at DOUBLE PRECISION NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0
                )
                """
            )

    def __getitem__(self, email: str) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE email = %s", (email,))
            row = cur.fetchone()
        if row is None:
            raise KeyError(email)
        return dict(row)

    def __setitem__(self, email: str, user: dict[str, Any]) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (email, password_hash, tenant_id, role, account_type, full_name)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT(email) DO UPDATE SET
                    password_hash = EXCLUDED.password_hash,
                    tenant_id = EXCLUDED.tenant_id,
                    role = EXCLUDED.role,
                    account_type = EXCLUDED.account_type,
                    full_name = EXCLUDED.full_name
                """,
                (
                    email,
                    user["password_hash"],
                    user["tenant_id"],
                    user["role"],
                    user.get("account_type", "organization"),
                    user.get("full_name", ""),
                ),
            )

    def __delitem__(self, email: str) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE email = %s", (email,))
            deleted = cur.rowcount
        if deleted == 0:
            raise KeyError(email)

    def __iter__(self) -> Iterator[str]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT email FROM users")
            rows = cur.fetchall()
        return iter(r["email"] for r in rows)

    def __len__(self) -> int:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM users")
            row = cur.fetchone()
        return int(row["cnt"])

    def clear(self) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM users")
            cur.execute("DELETE FROM password_resets")

    def create_reset_token(self, email: str, ttl_seconds: int = 900) -> str:
        raw_token = secrets.token_urlsafe(16)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        expires_at = time.time() + ttl_seconds
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE password_resets SET used = 1 WHERE email = %s", (email,))
            cur.execute(
                "INSERT INTO password_resets (email, token_hash, expires_at, used) VALUES (%s, %s, %s, 0)",
                (email, token_hash, expires_at),
            )
        return raw_token

    def verify_and_consume_reset_token(self, email: str, raw_token: str) -> bool:
        token_hash = hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()
        now = time.time()
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id FROM password_resets
                WHERE email = %s AND token_hash = %s AND used = 0 AND expires_at >= %s
                ORDER BY id DESC LIMIT 1
                """,
                (email, token_hash, now),
            )
            row = cur.fetchone()
            if not row:
                return False
            cur.execute("UPDATE password_resets SET used = 1 WHERE id = %s", (row["id"],))
        return True


def create_user_store() -> SQLiteUserStore | PostgresUserStore:
    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url.startswith(("postgres://", "postgresql://")):
        return PostgresUserStore(db_url)
    return SQLiteUserStore()
