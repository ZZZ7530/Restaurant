# 檔案用途註記：
# 這個檔案是 Restaurant 專案的 MySQL 連線工具，負責依照 Flask config 建立資料庫連線與 cursor。
# 在整體資料流中，它位於所有 Repository 與 MySQL 之間，讓 Repository 可以執行 SELECT/INSERT/UPDATE/DELETE。
# 主要串接 app/config.py 的 MYSQL_* 設定，以及 menu_repository、reservation_repository、order_repository 等資料存取檔案。
# 使用者打開菜單頁時，MenuRepository 會透過 get_cursor() 查詢 menu_categories 與 menu_items。
# 後端理解重點：get_cursor(dictionary=True) 讓查詢結果以欄位名稱字典形式回傳，方便 Service/template 使用。
# 口試重點：前端不直接連 MySQL，資料會經由 Route、Service、Repository，再透過 db.py 建立連線查詢。

from contextlib import contextmanager

import mysql.connector
from flask import current_app


def get_connection():
    connection = mysql.connector.connect(
        host=current_app.config["MYSQL_HOST"],
        port=current_app.config["MYSQL_PORT"],
        user=current_app.config["MYSQL_USER"],
        password=current_app.config["MYSQL_PASSWORD"],
        database=current_app.config["MYSQL_DATABASE"],
        charset=current_app.config["MYSQL_CHARSET"],
        collation=current_app.config["MYSQL_COLLATION"],
        connection_timeout=current_app.config.get("MYSQL_CONNECT_TIMEOUT", 10),
        use_unicode=True,
    )
    connection.set_charset_collation(
        charset=current_app.config["MYSQL_CHARSET"],
        collation=current_app.config["MYSQL_COLLATION"],
    )
    cursor = connection.cursor()
    try:
        cursor.execute(
            "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        time_zone = str(current_app.config.get("MYSQL_TIME_ZONE") or "").strip()
        if time_zone:
            cursor.execute("SET time_zone = %s", (time_zone,))
    finally:
        cursor.close()
    return connection


@contextmanager
def get_cursor(commit=False):
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        yield cursor
        if commit:
            connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
