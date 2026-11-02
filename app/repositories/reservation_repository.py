# 檔案用途註記：
# 這個檔案是 Restaurant 訂位資料的 Repository 層，負責用 SQL 讀寫 MySQL 的 reservations 資料表。
# 在整體資料流中，它位於 ReservationService 與 MySQL 之間，透過 get_cursor() 執行 INSERT/SELECT/UPDATE/DELETE。
# 主要串接 app/repositories/db.py，以及 app/services/reservation_service.py。
# 使用者送出線上訂位時，Service 會呼叫 create()，把姓名、電話、日期、時間、人數與備註寫入 reservations。
# 後端理解重點：create() 使用 commit=True 寫入資料庫，並回傳 lastrowid 作為新訂位 id。
# 口試重點：前端欄位最後會對應到 reservations 表的 customer_name、customer_phone、reservation_date、reservation_time、party_size、note。

from app.repositories.db import get_cursor


class ReservationRepository:
    @staticmethod
    def create(data):
        sql = """
            INSERT INTO reservations (
                customer_name, customer_phone, reservation_date,
                reservation_time, party_size, note
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        values = (
            data["customer_name"],
            data["customer_phone"],
            data["reservation_date"],
            data["reservation_time"],
            data["party_size"],
            data.get("note"),
        )
        with get_cursor(commit=True) as cursor:
            cursor.execute(sql, values)
            return cursor.lastrowid

    @staticmethod
    def list_all():
        sql = """
            SELECT
                id, customer_name, customer_phone, reservation_date,
                reservation_time, party_size, note, status, created_at
            FROM reservations
            ORDER BY reservation_date DESC, reservation_time DESC, created_at DESC
        """
        with get_cursor() as cursor:
            cursor.execute(sql)
            return cursor.fetchall()

    @staticmethod
    def get_by_id(reservation_id):
        sql = """
            SELECT
                id, customer_name, customer_phone, reservation_date,
                reservation_time, party_size, note, status, created_at
            FROM reservations
            WHERE id = %s
        """
        with get_cursor() as cursor:
            cursor.execute(sql, (reservation_id,))
            return cursor.fetchone()

    @staticmethod
    def update(reservation_id, data):
        sql = """
            UPDATE reservations
            SET
                customer_name = %s,
                customer_phone = %s,
                reservation_date = %s,
                reservation_time = %s,
                party_size = %s,
                note = %s,
                status = %s
            WHERE id = %s
        """
        values = (
            data["customer_name"],
            data["customer_phone"],
            data["reservation_date"],
            data["reservation_time"],
            data["party_size"],
            data.get("note"),
            data["status"],
            reservation_id,
        )
        with get_cursor(commit=True) as cursor:
            cursor.execute(sql, values)

    @staticmethod
    def delete(reservation_id):
        sql = "DELETE FROM reservations WHERE id = %s"
        with get_cursor(commit=True) as cursor:
            cursor.execute(sql, (reservation_id,))
