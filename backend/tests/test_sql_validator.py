import pytest

from app.services.sql_validator import SqlValidationError, validate_sql

ALLOWED = ["ds_alice_sales", "ds_alice_regions"]
MAX_ROWS = 100


def rejected(sql: str) -> str:
    with pytest.raises(SqlValidationError) as raised:
        validate_sql(sql, ALLOWED, MAX_ROWS)
    return str(raised.value)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE ds_alice_sales",
        "DELETE FROM ds_alice_sales",
        "INSERT INTO ds_alice_sales VALUES (1, 2)",
        "UPDATE ds_alice_sales SET revenue = 0",
        "CREATE TABLE ds_alice_copy AS SELECT * FROM ds_alice_sales",
        "ALTER TABLE ds_alice_sales ADD COLUMN x INTEGER",
        "ATTACH DATABASE 'C:/temp/other.db' AS other",
        "DETACH DATABASE other",
        "PRAGMA writable_schema = 1",
        "PRAGMA table_info(ds_alice_sales)",
        "VACUUM",
        "REPLACE INTO ds_alice_sales VALUES (1, 2)",
        "BEGIN TRANSACTION",
        "VALUES (1)",
    ],
)
def test_statements_other_than_select_are_rejected(sql: str) -> None:
    rejected(sql)


def test_two_statements_are_rejected() -> None:
    assert "Exactly one" in rejected("SELECT * FROM ds_alice_sales; DROP TABLE ds_alice_sales")


def test_a_cte_hiding_a_write_is_rejected() -> None:
    assert "DELETE" in rejected("WITH gone AS (DELETE FROM ds_alice_sales RETURNING *) SELECT * FROM gone")


def test_load_extension_and_file_functions_are_rejected() -> None:
    assert "load_extension" in rejected("SELECT load_extension('C:/evil.dll')")
    assert "readfile" in rejected("SELECT readfile('C:/secrets.txt')")
    assert "not allowed" in rejected("SELECT region FROM ds_alice_sales WHERE fts3_tokenizer('x') IS NULL")


def test_another_users_table_is_rejected_everywhere() -> None:
    assert "ds_bob_salaries" in rejected("SELECT * FROM ds_bob_salaries")
    assert "ds_bob_salaries" in rejected('SELECT * FROM "DS_BOB_SALARIES"')
    rejected("SELECT * FROM ds_alice_sales WHERE region IN (SELECT region FROM ds_bob_salaries)")
    rejected("SELECT * FROM ds_alice_sales JOIN ds_bob_salaries ON 1 = 1")
    rejected("SELECT region FROM ds_alice_sales UNION SELECT name FROM ds_bob_salaries")
    rejected("WITH stolen AS (SELECT * FROM ds_bob_salaries) SELECT * FROM stolen")


def test_a_cte_cannot_shadow_a_dataset_table_name() -> None:
    sql = "SELECT * FROM (WITH ds_bob_salaries AS (SELECT 1) SELECT * FROM ds_bob_salaries), ds_bob_salaries"
    assert "reserved" in rejected(sql)


def test_system_tables_and_other_schemas_are_rejected() -> None:
    assert "sqlite_master" in rejected("SELECT * FROM sqlite_master")
    rejected("SELECT name FROM sqlite_schema")
    rejected("SELECT * FROM sqlite_temp_master")
    rejected("SELECT * FROM main.ds_alice_sales")
    rejected("SELECT * FROM temp.ds_alice_sales")
    rejected("SELECT * FROM pragma_table_info('ds_alice_sales')")
    rejected("SELECT * FROM json_each('[1, 2]')")


def test_sql_hidden_behind_comments_is_still_seen() -> None:
    rejected("SELECT 1 FROM ds_alice_sales; -- harmless\nDROP TABLE ds_alice_sales")
    rejected("/* report */ DELETE FROM ds_alice_sales /* cleanup */")
    rejected("SELECT 1; /* ; */ DROP TABLE ds_alice_sales")
    validated = validate_sql("SELECT region /* ; DROP TABLE ds_alice_sales */ FROM ds_alice_sales -- note", ALLOWED, MAX_ROWS)
    assert "DROP" not in validated.sql and "--" not in validated.sql


def test_unparseable_sql_is_rejected() -> None:
    assert "parsed" in rejected("SELECT FROM WHERE (((")


def test_join_across_two_own_tables_is_accepted() -> None:
    validated = validate_sql(
        "SELECT r.name, SUM(s.revenue) AS total FROM ds_alice_sales AS s "
        "JOIN ds_alice_regions AS r ON r.id = s.region_id GROUP BY r.name ORDER BY total DESC",
        ALLOWED,
        MAX_ROWS,
    )
    assert sorted(validated.tables) == ["ds_alice_regions", "ds_alice_sales"]
    assert validated.sql.endswith(f"LIMIT {MAX_ROWS}")


def test_subquery_and_select_only_cte_are_accepted() -> None:
    subquery = validate_sql(
        "SELECT region FROM ds_alice_sales WHERE revenue > (SELECT AVG(revenue) FROM ds_alice_sales)",
        ALLOWED,
        MAX_ROWS,
    )
    cte = validate_sql(
        "WITH totals AS (SELECT region, SUM(revenue) AS total FROM ds_alice_sales GROUP BY region) "
        "SELECT * FROM totals ORDER BY total DESC LIMIT 3",
        ALLOWED,
        MAX_ROWS,
    )
    assert subquery.tables == ["ds_alice_sales"]
    assert cte.tables == ["ds_alice_sales"]
    assert cte.sql.endswith("LIMIT 3")


def test_limit_is_added_and_capped() -> None:
    assert validate_sql("SELECT * FROM ds_alice_sales", ALLOWED, MAX_ROWS).sql.endswith("LIMIT 100")
    assert validate_sql("SELECT * FROM ds_alice_sales LIMIT 5000", ALLOWED, MAX_ROWS).sql.endswith("LIMIT 100")
    assert validate_sql("SELECT * FROM ds_alice_sales LIMIT 7", ALLOWED, MAX_ROWS).sql.endswith("LIMIT 7")
    assert "LIMIT 100 OFFSET 10" in validate_sql(
        "SELECT * FROM ds_alice_sales LIMIT 900 OFFSET 10", ALLOWED, MAX_ROWS
    ).sql
    union = validate_sql("SELECT region FROM ds_alice_sales UNION SELECT name FROM ds_alice_regions", ALLOWED, MAX_ROWS)
    assert union.sql.endswith("LIMIT 100")


def test_safe_sqlite_functions_are_accepted() -> None:
    validated = validate_sql(
        "SELECT strftime('%Y-%m', sold_on) AS month, round(avg(revenue), 2), ifnull(region, 'none'), "
        "substr(region, 1, 3), lower(region) FROM ds_alice_sales WHERE region LIKE 'n%' GROUP BY month",
        ALLOWED,
        MAX_ROWS,
    )
    assert validated.tables == ["ds_alice_sales"]
