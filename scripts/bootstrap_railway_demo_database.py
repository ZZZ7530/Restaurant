import argparse
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app
from app.repositories.db import get_connection


DEMO_ENVIRONMENT = "railway-demo"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SCHEMA_PATH = PROJECT_ROOT / "database" / "railway_demo_schema.sql"
SEED_PATH = PROJECT_ROOT / "database" / "railway_demo_seed.sql"
FORBIDDEN_SQL_KEYWORDS = ("DROP DATABASE", "DROP TABLE", "TRUNCATE")


def _validate_sql(sql, source_name):
    normalized = sql.upper()
    if any(keyword in normalized for keyword in FORBIDDEN_SQL_KEYWORDS):
        raise ValueError(f"Unsafe SQL keyword found in {source_name}.")
    if "CREATE DATABASE" in normalized or "\nUSE " in normalized:
        raise ValueError(f"Database selection is not allowed in {source_name}.")
    return sql


def _read_sql(path):
    return _validate_sql(path.read_text(encoding="utf-8-sig"), path.name)


def validate_target(config, environment, confirmed_database):
    host = str(config.get("MYSQL_HOST") or "").strip().lower()
    database = str(config.get("MYSQL_DATABASE") or "").strip()

    if environment != DEMO_ENVIRONMENT:
        raise ValueError("Use --environment railway-demo to run this script.")
    if not config.get("RAILWAY_DEMO_BOOTSTRAP"):
        raise ValueError("RAILWAY_DEMO_BOOTSTRAP must be true for demo initialization.")
    if str(config.get("FLASK_ENV") or "").strip().lower() != "production":
        raise ValueError("Demo initialization requires FLASK_ENV=production.")
    if not host or host in LOCAL_HOSTS or not host.endswith(".railway.internal"):
        raise ValueError("Demo initialization requires a Railway private MySQL host.")
    if not database or confirmed_database != database:
        raise ValueError("--confirm-database must exactly match MYSQL_DATABASE.")


def execute_sql_script(cursor, sql):
    for result in cursor.execute(sql, multi=True) or ():
        if getattr(result, "with_rows", False):
            result.fetchall()


def initialize_demo_database(connection, schema_sql, seed_sql):
    cursor = connection.cursor()
    try:
        execute_sql_script(cursor, schema_sql)
        execute_sql_script(cursor, seed_sql)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Initialize only the Railway demonstration database."
    )
    parser.add_argument("--environment", required=True)
    parser.add_argument("--confirm-database", required=True)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate configuration and SQL without connecting to MySQL.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    app = create_app()
    with app.app_context():
        validate_target(app.config, args.environment, args.confirm_database)
        schema_sql = _read_sql(SCHEMA_PATH)
        seed_sql = _read_sql(SEED_PATH)

        if args.dry_run:
            print("Railway demo database validation passed.")
            return

        connection = get_connection()
        try:
            initialize_demo_database(connection, schema_sql, seed_sql)
        finally:
            connection.close()

    print("Railway demo database initialized without deleting existing data.")


if __name__ == "__main__":
    main()
