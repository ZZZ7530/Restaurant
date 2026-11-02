import importlib.util
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "database" / "railway_demo_schema.sql"
SEED_PATH = PROJECT_ROOT / "database" / "railway_demo_seed.sql"
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "bootstrap_railway_demo_database.py"


def load_bootstrap_module():
    spec = importlib.util.spec_from_file_location("railway_demo_bootstrap", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def demo_config(**overrides):
    config = {
        "FLASK_ENV": "production",
        "RAILWAY_DEMO_BOOTSTRAP": True,
        "MYSQL_HOST": "mysql.railway.internal",
        "MYSQL_DATABASE": "railway_demo",
    }
    config.update(overrides)
    return config


def test_demo_schema_contains_all_runtime_tables():
    schema = SCHEMA_PATH.read_text(encoding="utf-8-sig").lower()
    expected_tables = {
        "admin_users",
        "menu_categories",
        "menu_items",
        "reservations",
        "orders",
        "restaurant_tables",
        "order_items",
        "restaurant_settings",
        "daily_menu_prices",
        "line_customer_bindings",
    }

    for table in expected_tables:
        assert f"create table if not exists {table}" in schema


def test_demo_schema_does_not_select_or_create_a_database():
    schema = SCHEMA_PATH.read_text(encoding="utf-8-sig").lower()

    assert "create database" not in schema
    assert "\nuse " not in schema


def test_demo_sql_has_no_destructive_commands():
    for path in (SCHEMA_PATH, SEED_PATH):
        sql = path.read_text(encoding="utf-8-sig").lower()
        assert "drop database" not in sql
        assert "drop table" not in sql
        assert "truncate" not in sql


def test_demo_seed_only_contains_presentation_data_and_missing_row_guards():
    seed = SEED_PATH.read_text(encoding="utf-8-sig").lower()

    assert "insert into restaurant_tables" in seed
    assert "insert into menu_categories" in seed
    assert "insert into menu_items" in seed
    assert "insert into restaurant_settings" in seed
    assert "where not exists" in seed
    assert "insert into admin_users" not in seed
    assert "insert into reservations" not in seed
    assert "insert into orders" not in seed
    assert "insert into order_items" not in seed
    assert "insert into line_customer_bindings" not in seed
    assert "on duplicate key update" not in seed


def test_bootstrap_rejects_non_railway_or_local_targets():
    module = load_bootstrap_module()

    with pytest.raises(ValueError, match="railway-demo"):
        module.validate_target(demo_config(), "local", "railway_demo")

    with pytest.raises(ValueError, match="Railway private"):
        module.validate_target(
            demo_config(MYSQL_HOST="localhost"), "railway-demo", "railway_demo"
        )


def test_bootstrap_requires_explicit_flag_production_and_database_confirmation():
    module = load_bootstrap_module()

    with pytest.raises(ValueError, match="RAILWAY_DEMO_BOOTSTRAP"):
        module.validate_target(
            demo_config(RAILWAY_DEMO_BOOTSTRAP=False), "railway-demo", "railway_demo"
        )

    with pytest.raises(ValueError, match="FLASK_ENV=production"):
        module.validate_target(
            demo_config(FLASK_ENV="development"), "railway-demo", "railway_demo"
        )

    with pytest.raises(ValueError, match="confirm-database"):
        module.validate_target(demo_config(), "railway-demo", "other_database")


def test_bootstrap_executes_schema_and_seed_once_without_destructive_sql():
    module = load_bootstrap_module()
    statements = []

    class Cursor:
        def execute(self, sql, multi=False):
            statements.append((sql, multi))
            return iter(())

        def close(self):
            return None

    class Connection:
        def __init__(self):
            self.commits = 0
            self.rollbacks = 0

        def cursor(self):
            return Cursor()

        def commit(self):
            self.commits += 1

        def rollback(self):
            self.rollbacks += 1

    connection = Connection()
    schema = module._read_sql(SCHEMA_PATH)
    seed = module._read_sql(SEED_PATH)

    module.initialize_demo_database(connection, schema, seed)

    assert len(statements) == 2
    assert all(multi is True for _, multi in statements)
    assert connection.commits == 1
    assert connection.rollbacks == 0


def test_bootstrap_refuses_unsafe_sql():
    module = load_bootstrap_module()

    with pytest.raises(ValueError, match="Unsafe SQL"):
        module._validate_sql("DROP TABLE menu_items;", "unsafe.sql")
