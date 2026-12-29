import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"clean_data"}
FORBIDDEN_EXPRESSIONS = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Command,
    exp.Copy,
    exp.Attach,
    exp.Pragma,
)


def validate_readonly_sql(sql: str, allowed_tables: set[str] | None = None) -> str:
    valid_tables = allowed_tables if allowed_tables is not None else ALLOWED_TABLES
    statements = sqlglot.parse(sql, read="duckdb")
    if len(statements) != 1:
        raise ValueError("Only a single SELECT statement is allowed.")

    tree = statements[0]
    if not isinstance(tree, exp.Select):
        raise ValueError("Only SELECT queries are permitted.")

    if any(tree.find(node) for node in FORBIDDEN_EXPRESSIONS):
        raise ValueError("Forbidden SQL operation detected.")

    for table in tree.find_all(exp.Table):
        if table.name.lower() not in valid_tables:
            raise ValueError(f"Unauthorized table access: {table.name}")

    return tree.sql(dialect="duckdb")
