# 檔案用途註記：
# 這個檔案是 Restaurant 後台管理員資料的 Repository，負責從 MySQL admin_users 資料表查詢管理員帳號。
# 在整體資料流中，它位於 AuthService 之後，專門處理 SQL 與資料庫 cursor，不負責判斷登入是否成功。
# 主要串接 app/services/auth_service.py、app/repositories/db.py，以及 database/schema.sql 的 admin_users 資料表。
# 使用者登入後台時，AuthService 會透過 find_by_username(username) 查出帳號、password_hash、角色與啟用狀態。
# 口試重點：Repository 負責資料存取，Service 負責商業邏輯，這樣登入流程分層清楚。
from app.repositories.db import get_cursor


class AdminRepository:
    @staticmethod
    def find_by_username(username):
        sql = """
            SELECT id, username, password_hash, display_name, role, is_active
            FROM admin_users
            WHERE username = %s
            LIMIT 1
        """
        with get_cursor() as cursor:
            cursor.execute(sql, (username,))
            return cursor.fetchone()
