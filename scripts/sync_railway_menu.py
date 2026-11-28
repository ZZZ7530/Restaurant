"""Synchronize only the approved Restaurant menu on Railway."""

import argparse
import hashlib
import json
import os
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import mysql.connector


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "database" / "railway_full_menu.json"
PRICE_PATH = ROOT / "app" / "config" / "menu_price_mapping.json"
STATIC_ROOT = ROOT / "app" / "static"
TARGET = {
    "RAILWAY_PROJECT_NAME": "disciplined-vibrancy",
    "RAILWAY_ENVIRONMENT_NAME": "production",
    "RAILWAY_SERVICE_NAME": "triumphant-vibrancy",
    "FLASK_ENV": "production",
    "MYSQL_HOST": "mysql.railway.internal",
    "MYSQL_DATABASE": "railway",
}
WRITE_FLAG = "RAILWAY_MENU_SYNC_WRITE"
TARGET_ID_OPTIONS = {
    "RAILWAY_PROJECT_ID": "expect_project_id",
    "RAILWAY_ENVIRONMENT_ID": "expect_environment_id",
    "RAILWAY_SERVICE_ID": "expect_service_id",
}
TARGET_IDS = (*TARGET_ID_OPTIONS, "RAILWAY_DEPLOYMENT_ID")
NAME_COLUMNS = {
    "menu_categories": "name",
    "menu_items": "name",
    "daily_menu_prices": "item_name",
}
NAME_COLLATION = "utf8mb4_unicode_ci"
CATEGORY_FIELDS = ("name", "description", "sort_order", "is_active")
ITEM_FIELDS = ("name", "category", "description", "base_price", "image_url",
               "is_available", "is_featured", "sort_order")
DAILY_FIELDS = ("item_name", "price_text", "is_active")


class SyncError(ValueError):
    pass


def connection_options(env, args):
    if (
        args.environment != "railway-demo"
        or args.confirm_database != TARGET["MYSQL_DATABASE"]
        or any(env.get(key) != value for key, value in TARGET.items())
        or any(env.get(key) != str(getattr(args, option)) for key, option in TARGET_ID_OPTIONS.items())
        or not env.get("RAILWAY_DEPLOYMENT_ID")
    ):
        raise SyncError("Target must be the designated Railway Demo Web deployment and database.")
    if args.apply and (env.get(WRITE_FLAG) != "true" or not args.expect_plan):
        raise SyncError("Apply requires the write flag and a reviewed dry-run plan hash.")
    if args.verify and args.expect_ids is None:
        raise SyncError("Verify requires the existing IDs from the reviewed dry-run.")
    if not env.get("MYSQL_USER") or not env.get("MYSQL_PASSWORD"):
        raise SyncError("Required Railway MySQL credentials are missing.")
    port = env.get("MYSQL_PORT", "")
    if not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535:
        raise SyncError("Invalid Railway MySQL port.")
    return {
        "host": TARGET["MYSQL_HOST"], "database": TARGET["MYSQL_DATABASE"], "port": int(port),
        "user": env["MYSQL_USER"], "password": env["MYSQL_PASSWORD"],
        "charset": "utf8mb4", "connection_timeout": 10,
    }


def indexed(rows, key, label, conflicts):
    result = {}
    seen = set()
    for row in rows:
        name = row[key]
        normalized = unicodedata.normalize("NFKC", name).strip().casefold()
        if not normalized or normalized in seen:
            conflicts.append(f"Duplicate or empty {label}: {name}")
        seen.add(normalized)
        result[name] = row
    return result


def validate_prices(manifest, menu_service, price_mapping):
    daily = {row["item_name"]: row["price_text"] for row in manifest["daily_prices"] if row["is_active"]}
    effective = []
    for row in manifest["items"]:
        item = menu_service.normalize_public_item(
            {**row, "price": Decimal(row["base_price"])}, price_mapping, daily
        )
        effective.append({
            "name": item["name"], "label": item["display_price_label"],
            "order_label": item["price_label"], "price": item["price"],
            "market": item["is_market_price"],
            "options": [[option["specification"], option["price"]] for option in item["price_options"]],
        })
    if effective != manifest["effective_prices"]:
        raise SyncError("Effective menu prices or options differ from the approved manifest.")


def read_snapshot(cursor, lock=False):
    suffix = " FOR UPDATE" if lock else ""
    cursor.execute("SELECT id, name, description, sort_order, is_active "
                   "FROM menu_categories ORDER BY id" + suffix)
    categories = cursor.fetchall()
    names = {row["id"]: row["name"] for row in categories}
    cursor.execute("SELECT id, category_id, name, description, price, image_url, "
                   "is_available, is_featured, sort_order FROM menu_items ORDER BY id" + suffix)
    items = cursor.fetchall()
    for row in items:
        row["category"] = names.get(row.pop("category_id"))
        row["base_price"] = format(row.pop("price"), ".2f")
    cursor.execute("SELECT id, item_name, price_text, is_active FROM daily_menu_prices ORDER BY id" + suffix)
    return {"categories": categories, "items": items, "daily_prices": cursor.fetchall()}


def require_table_metadata(cursor):
    cursor.execute(
        "SELECT t.TABLE_NAME AS table_name, t.ENGINE AS engine, c.COLLATION_NAME AS collation "
        "FROM information_schema.TABLES AS t "
        "JOIN information_schema.COLUMNS AS c ON c.TABLE_SCHEMA = t.TABLE_SCHEMA "
        "AND c.TABLE_NAME = t.TABLE_NAME "
        "WHERE t.TABLE_SCHEMA = DATABASE() AND "
        "((t.TABLE_NAME = 'menu_categories' AND c.COLUMN_NAME = 'name') OR "
        "(t.TABLE_NAME = 'menu_items' AND c.COLUMN_NAME = 'name') OR "
        "(t.TABLE_NAME = 'daily_menu_prices' AND c.COLUMN_NAME = 'item_name'))"
    )
    metadata = {row["table_name"]: row for row in cursor.fetchall()}
    for table, column in NAME_COLUMNS.items():
        row = metadata.get(table)
        if row is None:
            raise SyncError(f"Required table or name column is missing: {table}.{column}")
        if (row["engine"] or "").upper() != "INNODB":
            raise SyncError(f"Expected InnoDB for {table}.")
        if row["collation"] != NAME_COLLATION:
            raise SyncError(f"Expected {NAME_COLLATION} for {table}.{column}.")


def check_name_groups(cursor, table, existing, desired, aliases=()):
    entries = (
        [("existing", name) for name in existing]
        + [("desired", name) for name in desired]
        + [("alias", name) for name in aliases]
    )
    if len(entries) < 2:
        return []
    # Group on the server using the verified column collation, including its
    # trailing-space and accent rules. SQL parameters carry all menu names.
    names_sql = " UNION ALL ".join(
        f"SELECT {slot} AS slot, CONVERT(%s USING utf8mb4) COLLATE {NAME_COLLATION} AS comparison_name"
        for slot in range(len(entries))
    )
    cursor.execute(
        "SELECT MIN(slot) AS first_slot, MAX(slot) AS last_slot, COUNT(*) AS members "
        f"FROM ({names_sql}) AS names GROUP BY comparison_name "
        "HAVING COUNT(*) > 1 ORDER BY MIN(slot)",
        tuple(name for _, name in entries),
    )
    conflicts = []
    for row in cursor.fetchall():
        first_source, first_name = entries[row["first_slot"]]
        last_source, last_name = entries[row["last_slot"]]
        if (row["members"] == 2 and first_source == "existing" and last_source == "desired"
                and first_name == last_name):
            continue
        conflict_type = "Alias conflict" if last_source == "alias" else "Database name conflict"
        conflicts.append(
            f"{conflict_type} in {table} ({row['members']} names): "
            f"{first_source}={first_name!r}, {last_source}={last_name!r}"
        )
    return conflicts


def database_name_conflicts(cursor, manifest, snapshot):
    sets = (
        ("menu_categories", "categories", manifest["categories"] + manifest["baseline_categories"], ()),
        ("menu_items", "items", manifest["items"], manifest["aliases"]),
        ("daily_menu_prices", "daily_prices", manifest["daily_prices"], manifest["aliases"]),
    )
    conflicts = []
    for table, key, desired, aliases in sets:
        column = NAME_COLUMNS[table]
        conflicts.extend(check_name_groups(
            cursor, table, (row[column] for row in snapshot[key]),
            (row[column] for row in desired), aliases,
        ))
    return conflicts


def add_change(changes, unchanged, table, key, current, desired, fields, baseline, conflicts):
    name = desired[key]
    before = {field: current[field] for field in fields} if current else None
    if before == desired:
        unchanged[table].append(name)
    elif current and before != baseline:
        conflicts.append(f"Unapproved existing values in {table}: {name}")
    else:
        changes.append({
            "table": table, "name": name, "id": current["id"] if current else None,
            "before": before, "after": desired,
        })


def make_plan(manifest, snapshot, static_root=STATIC_ROOT, target_scope=None, name_conflicts=()):
    changes, conflicts = [], list(name_conflicts)
    unchanged = {table: [] for table in snapshot}
    desired_categories = indexed(manifest["categories"], "name", "manifest category", conflicts)
    desired_items = indexed(manifest["items"], "name", "manifest item", conflicts)
    desired_daily = indexed(manifest["daily_prices"], "item_name", "manifest daily price", conflicts)
    categories = indexed(snapshot["categories"], "name", "category", conflicts)
    items = indexed(snapshot["items"], "name", "item", conflicts)
    daily = indexed(snapshot["daily_prices"], "item_name", "daily price", conflicts)
    baseline_categories = {row["name"]: row for row in manifest["baseline_categories"]}
    baseline_items = {row["name"]: row for row in manifest["baseline_items"]}

    for name in sorted(items.keys() - desired_items.keys()):
        alias = manifest["aliases"].get(name)
        conflicts.append(f"Alias conflict: {name} -> {alias}" if alias else f"Unexpected item: {name}")
    for name in sorted(baseline_items.keys() - items.keys()):
        conflicts.append(f"Expected Demo item is missing: {name}")
    for name in sorted(categories.keys() - desired_categories.keys() - baseline_categories.keys()):
        conflicts.append(f"Unexpected category: {name}")
    for name in sorted(daily.keys() - desired_daily.keys()):
        conflicts.append(f"Unexpected daily price: {name}")

    for name, desired in desired_categories.items():
        add_change(changes, unchanged, "categories", "name", categories.get(name), desired,
                   CATEGORY_FIELDS, None, conflicts)
    for name, desired in desired_items.items():
        image = desired["image_url"]
        path = (static_root / image).resolve()
        if not path.is_relative_to(static_root.resolve()) or not path.is_file():
            conflicts.append(f"Missing or invalid image file: {name}")
        if desired["category"] not in desired_categories or desired["is_available"] != 1:
            conflicts.append(f"Invalid category or availability in manifest: {name}")
        add_change(changes, unchanged, "items", "name", items.get(name), desired, ITEM_FIELDS,
                   baseline_items.get(name), conflicts)
    for name, desired in desired_daily.items():
        if name not in desired_items:
            conflicts.append(f"Daily price has no menu item: {name}")
        add_change(changes, unchanged, "daily_prices", "item_name", daily.get(name), desired,
                   DAILY_FIELDS, None, conflicts)
    for name, baseline in baseline_categories.items():
        current = categories.get(name)
        if current is None:
            conflicts.append(f"Expected Demo category is missing: {name}")
            continue
        desired = {**baseline, "is_active": 0}
        add_change(changes, unchanged, "categories", "name", current, desired, CATEGORY_FIELDS,
                   baseline, conflicts)

    ties = []
    for rank in sorted({row["sort_order"] for row in desired_items.values()}):
        source = [name for name, row in desired_items.items() if row["sort_order"] == rank]
        if len(source) > 1:
            existing = sorted((items[name]["id"], name) for name in source if name in items)
            projected = [name for _, name in existing] + [name for name in source if name not in items]
            ties.append({"sort_order": rank, "source": source, "railway": projected,
                         "differs": projected != source})
    existing_ids = {name: items[name]["id"] for name in baseline_items if name in items}
    plan = {"changes": changes, "conflicts": conflicts, "unchanged": unchanged,
            "existing_ids": existing_ids, "sort_ties": ties}
    canonical = json.dumps(
        [TARGET, target_scope, manifest, snapshot, plan], sort_keys=True, ensure_ascii=False
    )
    plan["plan_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return plan


def apply_plan(cursor, snapshot, plan):
    category_ids = {row["name"]: row["id"] for row in snapshot["categories"]}
    for change in plan["changes"]:
        desired = change["after"]
        row_id = change["id"]
        if change["table"] == "categories":
            if row_id is None:
                cursor.execute("INSERT INTO menu_categories (name, description, sort_order, is_active) "
                               "VALUES (%s, %s, %s, %s)",
                               tuple(desired[key] for key in CATEGORY_FIELDS))
                category_ids[desired["name"]] = cursor.lastrowid
            else:
                cursor.execute(
                    "UPDATE menu_categories SET is_active = 0 WHERE id = %s AND "
                    "NOT EXISTS (SELECT 1 FROM menu_items WHERE category_id = %s)",
                    (row_id, row_id),
                )
                if cursor.rowcount != 1:
                    raise SyncError("A Demo category could not be safely deactivated.")
        elif change["table"] == "items":
            values = (category_ids[desired["category"]],) + tuple(
                desired[key] for key in ITEM_FIELDS if key not in ("category", "name")
            )
            if row_id is None:
                cursor.execute(
                    "INSERT INTO menu_items (category_id, description, price, image_url, "
                    "is_available, is_featured, sort_order, name) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (*values, desired["name"]),
                )
            else:
                cursor.execute(
                    "UPDATE menu_items SET category_id=%s, description=%s, price=%s, image_url=%s, "
                    "is_available=%s, is_featured=%s, sort_order=%s WHERE id=%s", (*values, row_id),
                )
                if cursor.rowcount != 1:
                    raise SyncError("An existing menu item could not be updated.")
        else:
            cursor.execute("INSERT INTO daily_menu_prices (item_name, price_text, is_active) "
                           "VALUES (%s, %s, %s)", tuple(desired[key] for key in DAILY_FIELDS))


def run_sync(connection, manifest, args, static_root=STATIC_ROOT, target_scope=None):
    cursor = None
    connection.start_transaction(isolation_level="REPEATABLE READ", readonly=not args.apply)
    try:
        cursor = connection.cursor(dictionary=True)
        snapshot = read_snapshot(cursor, lock=args.apply)
        # Reading the target tables also holds their metadata locks until the
        # transaction ends. Check the engine and collation before any write.
        require_table_metadata(cursor)
        conflicts = database_name_conflicts(cursor, manifest, snapshot)
        plan = make_plan(manifest, snapshot, static_root, target_scope, conflicts)
        if args.apply:
            if plan["conflicts"] or plan["plan_hash"] != args.expect_plan:
                raise SyncError("Plan no longer matches the review or contains conflicts; run dry-run again.")
            apply_plan(cursor, snapshot, plan)
            updated = read_snapshot(cursor, lock=True)
            conflicts = database_name_conflicts(cursor, manifest, updated)
            after = make_plan(manifest, updated, static_root, target_scope, conflicts)
            if after["changes"] or after["conflicts"] or after["existing_ids"] != plan["existing_ids"]:
                raise SyncError("Post-write verification failed; transaction rolled back.")
            connection.commit()
        else:
            if args.verify and plan["existing_ids"] != args.expect_ids:
                plan["conflicts"].append("Existing item IDs differ from the reviewed dry-run.")
            connection.rollback()
        return plan
    except Exception:
        connection.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--confirm-database", required=True)
    for option in TARGET_ID_OPTIONS.values():
        parser.add_argument("--" + option.replace("_", "-"), type=UUID, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    for mode in ("dry-run", "apply", "verify"):
        modes.add_argument(f"--{mode}", action="store_true")
    parser.add_argument("--expect-plan")
    parser.add_argument("--expect-ids", type=json.loads)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        options = connection_options(os.environ, args)
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        price_mapping = json.loads(PRICE_PATH.read_text(encoding="utf-8"))
        sys.path.insert(0, str(ROOT))
        with patch("dotenv.load_dotenv", return_value=False):
            from app.services.menu_service import MenuService
        validate_prices(manifest, MenuService, price_mapping)
        connection = mysql.connector.connect(**options)
        try:
            target_scope = {key: os.environ[key] for key in TARGET_IDS}
            plan = run_sync(connection, manifest, args, target_scope=target_scope)
        finally:
            connection.close()
    except SyncError as error:
        print(error, file=sys.stderr)
        return 1
    except Exception:
        print("Menu sync did not complete; review the target with a new dry-run.", file=sys.stderr)
        return 1

    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return int(bool(plan["conflicts"] or (args.verify and plan["changes"])))


if __name__ == "__main__":
    sys.exit(main())
