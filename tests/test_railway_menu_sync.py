import json
import sqlite3
import unicodedata
from decimal import Decimal
from types import SimpleNamespace

import pytest
from flask import Flask

from app import create_app
from app.services.daily_price_service import DailyPriceService
from app.services.menu_service import MenuService
from app.services.order_service import OrderService
from scripts import sync_railway_menu as sync


APPROVED_IDS = {
    name: f"00000000-0000-4000-8000-{number:012d}"
    for number, name in enumerate(sync.TARGET_ID_OPTIONS, 1)
}


@pytest.fixture
def manifest():
    return json.loads(sync.MANIFEST_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def price_mapping():
    return json.loads(sync.PRICE_PATH.read_text(encoding="utf-8"))


def args(mode, *extra):
    target_args = [
        value
        for name, option in sync.TARGET_ID_OPTIONS.items()
        for value in ("--" + option.replace("_", "-"), APPROVED_IDS[name])
    ]
    return sync.parse_args(["--environment", "railway-demo", "--confirm-database", "railway",
                            *target_args, "--" + mode, *extra])


def mock_collation_key(name):
    return "".join(
        character for character in unicodedata.normalize("NFKD", name).rstrip().casefold()
        if not unicodedata.combining(character)
    )


def compare_test_names(left, right):
    left, right = mock_collation_key(left), mock_collation_key(right)
    return (left > right) - (left < right)


class MemoryDatabase:
    """SQLite exercises the statements and rollback without a MySQL connection."""

    def __init__(self, manifest):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.create_collation(sync.NAME_COLLATION, compare_test_names)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE menu_categories (
                id INTEGER PRIMARY KEY, name TEXT, description TEXT, sort_order INT, is_active INT
            );
            CREATE TABLE menu_items (
                id INTEGER PRIMARY KEY, category_id INTEGER REFERENCES menu_categories(id),
                name TEXT, description TEXT, price NUMERIC, image_url TEXT, is_available INT,
                is_featured INT, sort_order INT
            );
            CREATE TABLE daily_menu_prices (
                id INTEGER PRIMARY KEY, item_name TEXT, price_text TEXT, is_active INT
            );
        """)
        categories = {}
        for row in manifest["baseline_categories"]:
            cursor = self.db.execute("INSERT INTO menu_categories VALUES (NULL, ?, ?, ?, ?)",
                                     [row[key] for key in sync.CATEGORY_FIELDS])
            categories[row["name"]] = cursor.lastrowid
        for row in manifest["baseline_items"]:
            self.db.execute("INSERT INTO menu_items VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?)",
                            [categories[row["category"]], *[row[k] for k in sync.ITEM_FIELDS
                             if k != "category"]])
        self.commands = []
        self.failure_on = None
        self.commits = 0
        self.readonly = True
        self.metadata = {
            table: {"table_name": table, "engine": "InnoDB", "collation": sync.NAME_COLLATION}
            for table in sync.NAME_COLUMNS
        }

    def start_transaction(self, isolation_level, readonly):
        assert isolation_level == "REPEATABLE READ"
        self.readonly = readonly
        self.db.execute("BEGIN")

    def cursor(self, dictionary):
        assert dictionary
        return MemoryCursor(self)

    def commit(self):
        assert not self.readonly
        self.commits += 1
        self.db.commit()

    def rollback(self):
        self.db.rollback()

    def snapshot(self):
        cursor = self.cursor(dictionary=True)
        try:
            return sync.read_snapshot(cursor)
        finally:
            cursor.close()


class MemoryCursor:
    def __init__(self, connection):
        self.connection = connection
        self.cursor = connection.db.cursor()
        self.metadata_result = None

    def execute(self, statement, params=()):
        self.connection.commands.append(statement)
        if self.connection.readonly:
            assert statement.startswith("SELECT") and not statement.endswith("FOR UPDATE")
        if self.connection.failure_on and statement.startswith(self.connection.failure_on):
            raise RuntimeError("Injected write failure")
        self.metadata_result = None
        if "FROM information_schema.TABLES AS t" in statement:
            self.metadata_result = list(self.connection.metadata.values())
            return
        statement = statement.replace("CONVERT(%s USING utf8mb4)", "CAST(%s AS TEXT)")
        self.cursor.execute(statement.removesuffix(" FOR UPDATE").replace("%s", "?"), params)

    def fetchall(self):
        if self.metadata_result is not None:
            return self.metadata_result
        return [dict(row) for row in self.cursor.fetchall()]

    @property
    def rowcount(self):
        return self.cursor.rowcount

    @property
    def lastrowid(self):
        return self.cursor.lastrowid

    def close(self):
        self.cursor.close()


@pytest.fixture
def database(manifest):
    connection = MemoryDatabase(manifest)
    yield connection
    connection.db.close()


def test_manifest_preserves_approved_prices_and_catalog(manifest, price_mapping):
    assert len(manifest["items"]) == 60
    assert len({item["name"] for item in manifest["items"]}) == 60
    assert len(manifest["daily_prices"]) == 2
    assert len(manifest["categories"]) == 1
    assert len({item["category"] for item in manifest["items"]}) == 1
    assert sum(item["sort_order"] == 999 for item in manifest["items"]) == 11
    assert sum(Decimal(item["base_price"]) == 0 for item in manifest["items"]) == 9
    assert all(item["is_available"] and not item["is_featured"] and item["description"] is None
               for item in manifest["items"])
    sync.validate_prices(manifest, MenuService, price_mapping)


@pytest.mark.parametrize(("name", "expected"), [
    ("\u9b5a\u86cb", 45),
    ("\u4e09\u676f\u5c0f\u5377", 480),
    ("\u70e4\u660e\u8766", 200),
    ("\u849c\u84c9\u9f8d\u8766", 1280),
])
def test_shared_price_is_used_by_both_order_paths(monkeypatch, manifest, price_mapping, name, expected):
    row = next(row for row in manifest["items"] if row["name"] == name)
    daily = {row["item_name"]: row["price_text"] for row in manifest["daily_prices"]}
    item = MenuService.normalize_public_item({**row, "price": Decimal(row["base_price"])},
                                             price_mapping, daily)
    monkeypatch.setattr(MenuService, "list_synced_public_menu",
                        lambda: [{"name": row["category"], "items": [{**item, "id": 5}]}])
    monkeypatch.setattr("app.services.order_service.TableService.get_active_table",
                        lambda _: {"display_name": "Demo table"})
    monkeypatch.setattr("app.services.order_service.OrderRepository.create_order", lambda *_: 1)
    for method in ("notify_new_dine_in_order", "notify_new_takeout_order",
                   "notify_customer_takeout_order_success"):
        monkeypatch.setattr(f"app.services.order_service.LineService.{method}", lambda _: None)
    payload = {"items": [{"menu_item_id": 5, "quantity": 2, "unit_price": 999}],
               "table_number": "1", "customer_name": "Demo", "customer_phone": "demo",
               "pickup_date": "2026-01-01", "pickup_time": "12:00"}

    with Flask(__name__).app_context():
        assert MenuService.list_ai_recommendable_items()[0]["price"] == expected
        for create in (OrderService.create_order, OrderService.create_dine_in_order):
            result = create(payload)
            assert result["items"][0]["unit_price"] == expected
            assert result["total_amount"] == 2 * expected


@pytest.mark.parametrize(("name", "base"), [
    ("\u849c\u84c9\u9f8d\u8766", 1280),
    ("\u70e4\u660e\u8766", 200),
])
def test_explicit_market_overrides_base_but_missing_mapping_falls_back(manifest, price_mapping,
                                                                     name, base):
    item = next(item for item in manifest["items"] if item["name"] == name)
    row = {**item, "price": Decimal(item["base_price"])}
    explicit = MenuService.normalize_public_item(row, price_mapping, {})
    assert explicit["is_market_price"] and explicit["price"] == 0
    fallback = MenuService.normalize_public_item(row, {}, {})
    assert not fallback["is_market_price"] and fallback["price"] == base
    daily_market = MenuService.normalize_public_item(row, {row["name"]: "100"},
                                                     {row["name"]: "\u6642\u50f9"})
    assert daily_market["is_market_price"] and daily_market["price"] == 0


def test_unparseable_price_requires_confirmation(caplog):
    label = "invalid amount 100 or 200"
    result = MenuService.normalize_public_item({"name": "Demo", "price": 30}, {"Demo": label})
    assert result["is_market_price"] and result["price"] == 0
    assert result["display_price_label"] == MenuService.ASK_STORE_LABEL
    assert "confirmation required" in caplog.text
    assert label not in caplog.text


def test_menu_and_cart_pages_render_the_shared_fish_egg_price(monkeypatch, manifest, price_mapping):
    row = next(item for item in manifest["items"] if item["name"] == "\u9b5a\u86cb")
    item = MenuService.normalize_public_item({**row, "price": Decimal(row["base_price"])},
                                             price_mapping, {})
    category = {**manifest["categories"][0], "items": [{**item, "id": 5}]}
    monkeypatch.setattr(MenuService, "list_synced_public_menu", lambda: [category])
    monkeypatch.setattr("app.routes.public_routes.TableService.get_active_table",
                        lambda _: {"table_number": "1", "display_name": "Demo table"})

    class Config:
        TESTING = True
        SECRET_KEY = "test-only"
        RESTAURANT_NAME = "Demo menu"

    client = create_app(Config).test_client()
    for path in ("/menu", "/orders/takeout", "/table-order/1"):
        response = client.get(path)
        assert response.status_code == 200
        assert "1\u5169 / 45\u5143" in response.get_data(as_text=True)
        if path != "/menu":
            assert 'data-price="45"' in response.get_data(as_text=True)


def test_target_checks_are_fail_closed():
    env = {**sync.TARGET, **APPROVED_IDS, "RAILWAY_DEPLOYMENT_ID": "demo", "MYSQL_PORT": "3306",
           "MYSQL_USER": "dummy", "MYSQL_PASSWORD": "dummy"}
    assert sync.connection_options(env, args("dry-run"))["host"] == sync.TARGET["MYSQL_HOST"]
    for key in ("MYSQL_HOST", "MYSQL_DATABASE", "RAILWAY_PROJECT_NAME",
                "RAILWAY_ENVIRONMENT_NAME", "RAILWAY_SERVICE_NAME", "FLASK_ENV",
                "RAILWAY_DEPLOYMENT_ID"):
        with pytest.raises(sync.SyncError, match="Target"):
            sync.connection_options({**env, key: ""}, args("dry-run"))
    with pytest.raises(sync.SyncError, match="Target"):
        sync.connection_options(env, SimpleNamespace(environment="local", confirm_database="railway"))
    with pytest.raises(sync.SyncError, match="write flag"):
        sync.connection_options(env, args("apply", "--expect-plan", "dummy"))
    with pytest.raises(sync.SyncError, match="plan hash"):
        sync.connection_options({**env, sync.WRITE_FLAG: "true"}, args("apply"))
    with pytest.raises(sync.SyncError, match="IDs"):
        sync.connection_options(env, args("verify"))


@pytest.mark.parametrize("name", sync.TARGET_ID_OPTIONS)
def test_nonempty_but_wrong_railway_id_is_rejected(name):
    env = {**sync.TARGET, **APPROVED_IDS, "RAILWAY_DEPLOYMENT_ID": "dynamic",
           "MYSQL_PORT": "3306", "MYSQL_USER": "dummy", "MYSQL_PASSWORD": "dummy"}
    assert sync.connection_options(env, args("dry-run"))["database"] == "railway"
    with pytest.raises(sync.SyncError, match="Target"):
        sync.connection_options({**env, name: "00000000-0000-4000-8000-000000000099"},
                                args("dry-run"))


def test_resource_ids_are_required():
    with pytest.raises(SystemExit):
        sync.parse_args(["--environment", "railway-demo", "--confirm-database", "railway", "--dry-run"])


@pytest.mark.parametrize(("label", "amount"), [
    ("NT$1280/\u96bb", 1280),
    ("200/\u96bb", 200),
    ("NT$1,280/\u4efd", 1280),
    ("150\u5143", 150),
])
def test_daily_price_form_formats_remain_priceable(label, amount):
    row = DailyPriceService._normalize_form_data({
        "item_name": "Demo", "price_text": f" {label} ", "is_active": "1",
    })
    item = MenuService.normalize_public_item(
        {"name": "Demo", "price": 888}, {}, {row["item_name"]: row["price_text"]},
    )
    assert item["display_price_label"] == label
    assert item["price"] == amount and not item["is_market_price"]


@pytest.mark.parametrize(("mode", "table", "field", "value", "error"), [
    ("dry-run", "menu_categories", "engine", "MyISAM", "InnoDB"),
    ("verify", "menu_items", "collation", "utf8mb4_bin", "utf8mb4_unicode_ci"),
    ("apply", "daily_menu_prices", "engine", "MyISAM", "InnoDB"),
    ("dry-run", "daily_menu_prices", None, None, "missing"),
])
def test_unsafe_metadata_blocks_sync(manifest, database, mode, table, field, value, error):
    approved = sync.run_sync(database, manifest, args("dry-run"))
    if field is None:
        del database.metadata[table]
    else:
        database.metadata[table][field] = value
    database.commands.clear()
    with pytest.raises(sync.SyncError, match=error):
        sync.run_sync(database, manifest, args(mode, "--expect-plan", approved["plan_hash"],
                                               "--expect-ids", json.dumps(approved["existing_ids"])))
    assert all(sql.startswith("SELECT") for sql in database.commands)
    assert database.commits == 0


@pytest.mark.parametrize("table", sync.NAME_COLUMNS)
def test_database_collation_catches_conflicts_python_normalization_misses(database, table):
    cursor = database.cursor(dictionary=True)
    try:
        assert sync.indexed([{"name": "cafe"}, {"name": "caf\u00e9"}], "name", table, []) == {
            "cafe": {"name": "cafe"}, "caf\u00e9": {"name": "caf\u00e9"},
        }
        assert sync.check_name_groups(cursor, table, ["cafe"], ["cafe"]) == []
        conflicts = sync.check_name_groups(cursor, table, ["caf\u00e9"], ["cafe"])
        assert len(conflicts) == 1 and f"Database name conflict in {table}" in conflicts[0]
        assert sync.check_name_groups(cursor, table, [], ["cafe", "caf\u00e9"])
    finally:
        cursor.close()


def test_database_collation_catches_spelling_variant_of_legacy_alias(manifest, database):
    old_name = next(iter(manifest["aliases"]))
    database.db.execute("INSERT INTO daily_menu_prices VALUES (NULL, ?, 'other', 1)",
                        (old_name + " ",))
    plan = sync.run_sync(database, manifest, args("dry-run"))
    assert any("Alias conflict in daily_menu_prices" in value for value in plan["conflicts"])
    with pytest.raises(sync.SyncError, match="conflicts"):
        sync.run_sync(database, manifest, args("apply", "--expect-plan", plan["plan_hash"]))
    assert database.commits == 0


def test_sync_preserves_ids_and_repeats_without_writes(manifest, database):
    dry = sync.run_sync(database, manifest, args("dry-run"))
    assert not dry["conflicts"]
    assert len(dry["existing_ids"]) == 15
    assert dry["sort_ties"][0]["differs"]
    item_actions = [c for c in dry["changes"] if c["table"] == "items"]
    assert sum(c["id"] is None for c in item_actions) == 45
    assert sum(c["id"] is not None for c in item_actions) == 15
    assert all(sql.startswith("SELECT") for sql in database.commands)
    assert database.commits == 0

    sync.run_sync(database, manifest, args("apply", "--expect-plan", dry["plan_hash"]))
    database.commands.clear()
    verified = sync.run_sync(database, manifest, args("verify", "--expect-ids",
                                                       json.dumps(dry["existing_ids"])))
    assert not verified["changes"] and not verified["conflicts"]
    assert all(sql.startswith("SELECT") for sql in database.commands)

    after = database.snapshot()
    assert len(after["items"]) == 60 and len(after["categories"]) == 6
    assert all(item["is_available"] and item["category"] == manifest["categories"][0]["name"]
               for item in after["items"])
    assert sum(row["is_active"] for row in after["categories"]) == 1
    assert len(after["daily_prices"]) == 2
    assert verified["existing_ids"] == dry["existing_ids"]
    incorrect = dict(dry["existing_ids"])
    incorrect[next(iter(incorrect))] = 999
    mismatch = sync.run_sync(database, manifest, args("verify", "--expect-ids", json.dumps(incorrect)))
    assert mismatch["conflicts"]
    repeat = sync.run_sync(database, manifest, args("dry-run"))
    assert not repeat["changes"]
    database.commands.clear()
    sync.run_sync(database, manifest, args("apply", "--expect-plan", repeat["plan_hash"]))
    assert all(sql.startswith("SELECT") for sql in database.commands)


@pytest.mark.parametrize("kind", ["duplicate", "alias", "daily conflict", "unexpected daily", "extra item"])
def test_conflicts_are_reported_instead_of_writing(manifest, database, kind):
    snapshot = database.snapshot()
    if kind in {"duplicate", "alias", "extra item"}:
        name = snapshot["items"][0]["name"]
        if kind == "alias":
            name = next(iter(manifest["aliases"]))
        elif kind == "extra item":
            name = "unexpected item"
        database.db.execute("INSERT INTO menu_items SELECT NULL, category_id, ?, description, price, "
                            "image_url, is_available, is_featured, sort_order FROM menu_items WHERE id=1",
                            (name,))
    else:
        name = manifest["daily_prices"][0]["item_name"] if kind == "daily conflict" else "other"
        database.db.execute("INSERT INTO daily_menu_prices VALUES (NULL, ?, 'other', 1)", (name,))
    plan = sync.run_sync(database, manifest, args("dry-run"))
    expected = {"duplicate": "Duplicate", "alias": "Alias conflict", "daily conflict": "Unapproved",
                "unexpected daily": "Unexpected daily", "extra item": "Unexpected item"}
    assert any(expected[kind] in value for value in plan["conflicts"])
    with pytest.raises(sync.SyncError, match="conflicts"):
        sync.run_sync(database, manifest, args("apply", "--expect-plan", plan["plan_hash"]))
    assert database.commits == 0


def test_missing_images_block_the_plan(manifest, database):
    plan = sync.run_sync(database, manifest, args("dry-run"), sync.STATIC_ROOT / "missing")
    assert len([c for c in plan["conflicts"] if "image" in c]) == 60


def test_drift_after_review_is_rejected(manifest, database):
    plan = sync.run_sync(database, manifest, args("dry-run"))
    database.db.execute("UPDATE menu_items SET description='changed' WHERE id=1")
    baseline = database.snapshot()
    with pytest.raises(sync.SyncError, match="Plan no longer matches"):
        sync.run_sync(database, manifest, args("apply", "--expect-plan", plan["plan_hash"]))
    assert database.snapshot() == baseline
    assert database.commits == 0


def test_review_hash_is_bound_to_target_scope(manifest, database):
    plan = sync.run_sync(database, manifest, args("dry-run"), target_scope={"deployment": "first"})
    with pytest.raises(sync.SyncError, match="Plan no longer matches"):
        sync.run_sync(database, manifest, args("apply", "--expect-plan", plan["plan_hash"]),
                      target_scope={"deployment": "second"})
    assert database.commits == 0


def test_write_failure_rolls_back_previous_inserts_and_updates(manifest, database):
    baseline = database.snapshot()
    plan = sync.run_sync(database, manifest, args("dry-run"))
    database.failure_on = "INSERT INTO daily_menu_prices"
    with pytest.raises(RuntimeError, match="Injected write failure"):
        sync.run_sync(database, manifest, args("apply", "--expect-plan", plan["plan_hash"]))
    assert database.snapshot() == baseline
    assert database.commits == 0
