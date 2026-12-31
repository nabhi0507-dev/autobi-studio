import pytest
from app.data_engine.connectors import (
    build_google_sheet_csv_url,
    sanitize_table_name,
    validate_postgres_query,
)


def test_google_sheet_url_conversion():
    url = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit#gid=12345"
    csv_url = build_google_sheet_csv_url(url)
    assert csv_url == "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/export?format=csv&gid=12345"


def test_google_sheet_blocks_non_google_domains():
    with pytest.raises(ValueError, match="docs.google.com"):
        build_google_sheet_csv_url("http://169.254.169.254/latest/meta-data/")


def test_postgres_query_validation_allows_select_and_table():
    assert validate_postgres_query("sales_orders") == 'SELECT * FROM "sales_orders"'
    assert validate_postgres_query("SELECT id, amount FROM sales_orders;") == "SELECT id, amount FROM sales_orders"


def test_postgres_query_validation_blocks_writes():
    for bad in [
        "DROP TABLE users",
        "DELETE FROM orders",
        "SELECT * FROM orders; DROP TABLE orders",
        "UPDATE orders SET total = 0",
    ]:
        with pytest.raises(ValueError):
            validate_postgres_query(bad)


def test_sanitize_table_name():
    assert sanitize_table_name("My Sales Sheet! 2026") == "my_sales_sheet_2026"


def test_connector_pii_shield_masks_sensitive_columns():
    import pandas as pd
    from app.data_engine.connectors import apply_connector_pii_shield

    df = pd.DataFrame({
        "employee_id": ["E1", "E2"],
        "Email": ["alice@example.com", "bob@example.com"],
        "Phone": ["555-1234", "555-5678"],
        "salary": [90000, 105000],
    })
    masked_df, masked_cols = apply_connector_pii_shield(df, "tenant_demo")
    assert "Email" in masked_cols and "Phone" in masked_cols
    assert "salary" not in masked_cols
    assert masked_df["Email"].iloc[0] != "alice@example.com"
    assert masked_df["Phone"].iloc[0] != "555-1234"
    assert masked_df["salary"].iloc[0] == 90000
