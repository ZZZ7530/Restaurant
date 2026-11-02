# 檔案用途註記：
# 這個檔案是 Restaurant 後台登入驗證的 Service，負責檢查管理員帳號是否存在、是否啟用，以及密碼是否正確。
# 在整體資料流中，它位於 admin_routes.py 的 login_post() 和 AdminRepository 之間，封裝登入判斷邏輯。
# 主要串接 app/routes/admin_routes.py、app/repositories/admin_repository.py，以及 werkzeug.security.check_password_hash。
# 使用者送出 /admin/login 表單後，route 會呼叫 AuthService.authenticate(username, password) 驗證登入。
# 口試重點：Service 不直接寫 SQL，而是請 Repository 查帳號；密碼用雜湊驗證，不是明文比較。
from werkzeug.security import check_password_hash

from app.repositories.admin_repository import AdminRepository


class AuthService:
    @staticmethod
    def authenticate(username, password):
        user = AdminRepository.find_by_username(username)
        if not user or not user["is_active"]:
            return None
        if not check_password_hash(user["password_hash"], password):
            return None
        return user
