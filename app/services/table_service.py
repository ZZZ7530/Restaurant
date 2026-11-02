# 檔案用途註記：
# 這個檔案是 Restaurant 桌位資料的 Service 層，負責取得啟用桌位、依樓層分組桌位，以及查詢指定桌號是否有效。
# 在桌邊點餐資料流中，它位於 public_routes.py/admin_routes.py 與 TableRepository 之間。
# 主要串接 TableRepository、/table-order/<table_number> 動態 route，以及後台桌號 QR Code 管理頁。
# 使用者掃 QR Code 進入桌邊點餐頁時，public_routes.py 會呼叫 get_active_table(table_number) 驗證桌號。
# 後端理解重點：Service 本身不寫 SQL，而是把 table_number 清理後交給 Repository 查 restaurant_tables。
# 口試重點：系統靠 URL 裡的 table_number 查啟用桌位，確認有效後才顯示該桌點餐頁。

from app.repositories.table_repository import TableRepository


class TableService:
    @staticmethod
    def list_active_tables():
        return TableRepository.list_active()

    @staticmethod
    def list_active_tables_grouped_by_floor():
        floor_groups = []
        floor_index = {}
        for table in TableRepository.list_active():
            floor = table.get("floor") or "未分樓層"
            if floor not in floor_index:
                floor_index[floor] = {"floor": floor, "tables": []}
                floor_groups.append(floor_index[floor])
            floor_index[floor]["tables"].append(table)
        return floor_groups

    @staticmethod
    def get_active_table(table_number):
        return TableRepository.get_active_by_number(str(table_number).strip())
