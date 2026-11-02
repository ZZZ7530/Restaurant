# 檔案用途註記：
# 這個檔案定義 Restaurant 線上訂位的 Flask Blueprint routes，負責顯示訂位頁與接收訂位表單 POST。
# 在整體資料流中，它位於前端 reservation.html/reservation.js 與 ReservationService 之間。
# 主要串接 reservation.html、ReservationService、Flask request.form、jsonify，以及 MySQL 錯誤處理。
# 使用者打開 /reservations 會取得訂位頁，按下送出後 reservation.js 會 POST 到同一個 /reservations。
# 前端重點：create_reservation() 回傳 JSON message/error，reservation.js 依 response.ok 顯示成功或失敗。
# 口試重點：Route 不直接寫 SQL，而是把 request.form 交給 Service 驗證與建立訂位。

import mysql.connector
from flask import Blueprint, current_app, jsonify, render_template, request

from app.services.reservation_service import ReservationService


reservation_bp = Blueprint("reservation", __name__, url_prefix="/reservations")


@reservation_bp.get("")
def reservation_form():
    return render_template("reservation.html")


@reservation_bp.post("")
def create_reservation():
    try:
        reservation = ReservationService.create_reservation(request.form)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except mysql.connector.Error as exc:
        current_app.logger.exception("Failed to create reservation because MySQL is unavailable.")
        return jsonify({"error": f"資料庫連線失敗，請確認 MySQL 已啟動並可連線。({exc.errno})"}), 503
    except Exception:
        current_app.logger.exception("Unexpected error while creating reservation.")
        return jsonify({"error": "訂位建立時發生未預期錯誤，請查看伺服器終端機 traceback。"}), 500

    return jsonify({"message": "訂位已送出，店家將盡快確認。", "reservation": reservation}), 201
