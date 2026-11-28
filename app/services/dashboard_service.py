from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app

from app.repositories.dashboard_repository import DashboardRepository


class DashboardService:
    @staticmethod
    def get_counts():
        try:
            today = datetime.now(ZoneInfo("Asia/Taipei")).date()
        except ZoneInfoNotFoundError:
            current_app.logger.warning("dashboard_timezone_unavailable")
            today = None
        return DashboardRepository.get_counts(today)
