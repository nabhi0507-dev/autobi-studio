from unittest.mock import MagicMock, patch
from app.auth.user_store import PostgresUserStore, SQLiteUserStore, create_user_store


def test_create_user_store_defaults_to_sqlite(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("AUTH_DB_PATH", str(tmp_path / "local.db"))
    store = create_user_store()
    assert isinstance(store, SQLiteUserStore)


def test_create_user_store_uses_postgres_when_database_url_set(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@ep-demo.neon.tech/neondb?sslmode=require")
    mock_conn = MagicMock()
    with patch("psycopg2.connect", return_value=mock_conn):
        store = create_user_store()
    assert isinstance(store, PostgresUserStore)
    assert store.database_url.startswith("postgresql://")
