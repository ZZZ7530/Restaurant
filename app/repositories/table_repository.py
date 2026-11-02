# 檔案用途註記：
# 這個檔案是 Restaurant 桌位資料的 Repository 層，負責用 SQL 查詢 MySQL 的 restaurant_tables。
# 在桌邊點餐資料流中，它位於 TableService 與 MySQL 之間，提供啟用桌位清單與依桌號查詢啟用桌位。
# 主要串接 app/repositories/db.py 的 get_cursor()，以及 app/services/table_service.py。
# 使用者掃 QR Code 進入 /table-order/<table_number> 時，系統會間接呼叫 get_active_by_number(table_number)。
# 後端理解重點：查詢條件是 table_number = %s AND is_active = 1，因此停用或不存在的桌號不會通過。
# 口試重點：桌位資料來自 restaurant_tables，內用訂單實際綁定的是 orders.table_number。

from app.repositories.db import get_cursor


class TableRepository:
    @staticmethod
    def list_active():
        sql = """
            SELECT id, table_number, display_name, floor, is_active
            FROM restaurant_tables
            WHERE is_active = 1
            ORDER BY
                CASE floor WHEN '一樓' THEN 1 WHEN '二樓' THEN 2 ELSE 9 END,
                FIELD(table_number, '1', '2', '3', '5', '6', '27', '23', '22', '21', '20', '28', '26', '25', '01', '02', '03', '05', '06', '07', '08'),
                table_number
        """
        with get_cursor() as cursor:
            cursor.execute(sql)
            return cursor.fetchall()

    @staticmethod
    def get_active_by_number(table_number):
        sql = """
            SELECT id, table_number, display_name, floor, is_active
            FROM restaurant_tables
            WHERE table_number = %s AND is_active = 1
            LIMIT 1
        """
        with get_cursor() as cursor:
            cursor.execute(sql, (str(table_number),))
            return cursor.fetchone()
