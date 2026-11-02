# 檔案用途註記：
# 這個檔案定義 Restaurant 訂單相關 Flask Blueprint routes，負責顯示外帶頁與接收外帶/內用訂單 API。
# 在外帶資料流中，GET /orders/takeout 會回傳 takeout.html，POST /orders 會接收 takeout.js 傳來的 JSON。
# 主要串接 MenuService、OrderService、takeout.html、table_order.html、jsonify 與 MySQL 錯誤處理。
# 使用者打開外帶訂餐頁或送出外帶訂單時，會經過這個檔案的 takeout_form() 與 create_order()。
# 前端重點：create_order() 回傳 JSON message/error，takeout.js 依 response.ok 顯示送出結果。
# 口試重點：Route 不直接寫 SQL，而是把 request.get_json() 取得的訂單資料交給 OrderService。

import mysql.connector
from flask import Blueprint, current_app, jsonify, render_template, request

from app.services.menu_service import MenuService
from app.services.order_service import OrderService


order_bp = Blueprint("orders", __name__, url_prefix="/orders")


@order_bp.get("/takeout")
def takeout_form():
    categories = MenuService.list_synced_public_menu()
    return render_template("takeout.html", categories=categories)



@order_bp.post("")
def create_order():
    try:
        order = OrderService.create_order(request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except mysql.connector.Error as exc:
        current_app.logger.exception("Failed to create takeout order.")
        return jsonify({"error": f"資料庫寫入失敗，請確認 MySQL 可正常連線。({exc.errno})"}), 503
    except Exception:
        current_app.logger.exception("Unexpected error while creating takeout order.")
        return jsonify({"error": "訂單建立時發生未預期錯誤，請查看伺服器終端機 traceback。"}), 500

    return jsonify({"message": "外帶訂單已送出，店家將盡快確認。", "order": order}), 201


@order_bp.post("/dine-in")
def create_dine_in_order():
    try:
        order = OrderService.create_dine_in_order(request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except mysql.connector.Error as exc:
        current_app.logger.exception("Failed to create dine-in order.")
        return jsonify({"error": f"資料庫寫入失敗，請確認 MySQL 可正常連線。({exc.errno})"}), 503
    except Exception:
        current_app.logger.exception("Unexpected error while creating dine-in order.")
        return jsonify({"error": "內用訂單建立時發生未預期錯誤，請查看伺服器終端機 traceback。"}), 500

    return jsonify({"message": "內用訂單已送出，請稍候出餐。", "order": order}), 201
