from app import create_app
from app.repositories import db


class DatabaseConfig:
    TESTING = True
    SECRET_KEY = "test"
    DEBUG = False
    RESTAURANT_NAME = "測試餐廳"
    MYSQL_HOST = "mysql.railway.internal"
    MYSQL_PORT = 3306
    MYSQL_USER = "demo_user"
    MYSQL_PASSWORD = ""
    MYSQL_DATABASE = "railway_demo"
    MYSQL_CHARSET = "utf8mb4"
    MYSQL_COLLATION = "utf8mb4_unicode_ci"
    MYSQL_CONNECT_TIMEOUT = 7
    MYSQL_TIME_ZONE = "+08:00"


def test_connection_uses_timeout_and_optional_mysql_time_zone(monkeypatch):
    connection_kwargs = {}
    executed_sql = []

    class Cursor:
        def execute(self, sql, params=None):
            executed_sql.append((sql, params))

        def close(self):
            return None

    class Connection:
        def set_charset_collation(self, **kwargs):
            connection_kwargs["charset_collation"] = kwargs

        def cursor(self):
            return Cursor()

    def fake_connect(**kwargs):
        connection_kwargs.update(kwargs)
        return Connection()

    monkeypatch.setattr(db.mysql.connector, "connect", fake_connect)
    app = create_app(DatabaseConfig)

    with app.app_context():
        db.get_connection()

    assert connection_kwargs["connection_timeout"] == 7
    assert connection_kwargs["charset_collation"] == {
        "charset": "utf8mb4",
        "collation": "utf8mb4_unicode_ci",
    }
    assert executed_sql == [
        ("SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci", None),
        ("SET time_zone = %s", ("+08:00",)),
    ]
