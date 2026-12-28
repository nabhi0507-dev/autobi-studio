from pathlib import Path
import shutil
import duckdb

BASE_WORKSPACES = Path("workspaces").resolve()


def get_tenant_db_path(tenant_id: str) -> Path:
    safe_tenant = "".join(c for c in tenant_id if c.isalnum() or c in ("-", "_"))
    if not safe_tenant:
        raise ValueError("Invalid tenant_id.")
    tenant_dir = (BASE_WORKSPACES / safe_tenant).resolve()
    if not str(tenant_dir).startswith(str(BASE_WORKSPACES)):
        raise PermissionError("Path traversal blocked.")
    tenant_dir.mkdir(parents=True, exist_ok=True)
    return tenant_dir / "analytics.duckdb"


def get_sandboxed_connection(tenant_id: str, read_only: bool = True) -> duckdb.DuckDBPyConnection:
    db_path = get_tenant_db_path(tenant_id)
    con = duckdb.connect(str(db_path), read_only=read_only)
    if read_only:
        try:
            con.execute("SET enable_external_access = false;")
            con.execute("SET lock_configuration = true;")
        except Exception as e:
            if "locked" not in str(e).lower():
                raise
    return con


def nuke_workspace(tenant_id: str) -> bool:
    tenant_dir = get_tenant_db_path(tenant_id).parent
    if tenant_dir.exists():
        shutil.rmtree(tenant_dir)
        return True
    return False
