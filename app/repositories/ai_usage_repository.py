from app.repositories.db import get_cursor


class AiUsageRepository:
    @staticmethod
    def reserve(usage_date, limit):
        with get_cursor(commit=True) as cursor:
            cursor.execute("SET SESSION innodb_lock_wait_timeout = %s", (3,))
            cursor.execute(
                "INSERT INTO ai_daily_usage (usage_date) VALUES (%s) "
                "ON DUPLICATE KEY UPDATE usage_date = usage_date",
                (usage_date,),
            )
            cursor.execute(
                "UPDATE ai_daily_usage SET reserved_requests = reserved_requests + 1 "
                "WHERE usage_date = %s AND reserved_requests < %s",
                (usage_date, limit),
            )
            if cursor.rowcount not in (0, 1):
                raise RuntimeError("Unexpected AI usage update result")
            reserved = cursor.rowcount == 1
        # get_cursor commits and exits before the caller can send a paid request.
        return reserved
