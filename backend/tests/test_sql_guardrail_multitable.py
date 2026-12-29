import pytest
from app.security.sql_guardrail import validate_readonly_sql


def test_default_allows_only_clean_data():
    sql = "SELECT COUNT(*) FROM clean_data"
    assert "clean_data" in validate_readonly_sql(sql).lower()

    with pytest.raises(ValueError, match="Unauthorized table"):
        validate_readonly_sql("SELECT * FROM olist_customers_dataset")


def test_dynamic_single_and_join_tables_pass():
    allowed = {"clean_data", "olist_customers_dataset", "olist_orders_dataset"}

    single_sql = (
        'SELECT "customer_state", COUNT("customer_city") AS city_count '
        'FROM "olist_customers_dataset" GROUP BY "customer_state"'
    )
    assert validate_readonly_sql(single_sql, allowed_tables=allowed)

    join_sql = """
        SELECT c.customer_state, COUNT(o.order_id) AS total_orders
        FROM olist_customers_dataset AS c
        JOIN olist_orders_dataset AS o
          ON c.customer_id = o.customer_id
        GROUP BY c.customer_state
    """
    validated = validate_readonly_sql(join_sql, allowed_tables=allowed)
    assert "olist_customers_dataset" in validated.lower()
    assert "olist_orders_dataset" in validated.lower()


def test_unauthorized_table_in_join_is_blocked():
    allowed = {"clean_data", "olist_customers_dataset"}

    sneaky_join = """
        SELECT c.customer_id, s.secret_value
        FROM olist_customers_dataset AS c
        JOIN secret_admin_table AS s
          ON c.customer_id = s.customer_id
    """
    with pytest.raises(ValueError, match="Unauthorized table"):
        validate_readonly_sql(sneaky_join, allowed_tables=allowed)


def test_write_operations_blocked_even_on_allowed_tables():
    allowed = {"olist_customers_dataset"}

    with pytest.raises(ValueError):
        validate_readonly_sql("DROP TABLE olist_customers_dataset", allowed_tables=allowed)

    with pytest.raises(ValueError):
        validate_readonly_sql("DELETE FROM olist_customers_dataset", allowed_tables=allowed)
