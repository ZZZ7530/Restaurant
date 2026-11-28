from collections import deque

from flask import current_app
from mysql.connector import Error

from app.repositories.db import get_cursor


class DashboardRepository:
    @staticmethod
    def get_counts(today):
        counts = {"reservations": None, "takeout_orders": None, "menu_items": None}
        queries = deque()
        if today is not None:
            queries.extend((
                (
                    "reservations",
                    """
                    SELECT COUNT(*) AS total
                    FROM reservations
                    WHERE reservation_date = %s
                      AND status IN (%s, %s, %s)
                    """,
                    (today, "pending", "confirmed", "completed"),
                ),
                (
                    "takeout_orders",
                    """
                    SELECT COUNT(*) AS total
                    FROM orders
                    WHERE pickup_date = %s
                      AND order_type = %s
                      AND status <> %s
                    """,
                    (today, "takeout", "cancelled"),
                ),
            ))
        queries.append(("menu_items", "SELECT COUNT(*) AS total FROM menu_items", ()))

        while queries:
            metric = None
            try:
                with get_cursor() as cursor:
                    while queries:
                        metric, sql, params = queries.popleft()
                        cursor.execute(sql, params)
                        row = cursor.fetchone()
                        if row is None:
                            current_app.logger.warning("dashboard_stat_unavailable metric=%s", metric)
                        else:
                            counts[metric] = row["total"]
                        metric = None
            except Error:
                if metric is None:
                    current_app.logger.warning("dashboard_connection_unavailable")
                    break
                current_app.logger.warning("dashboard_stat_unavailable metric=%s", metric)
                # The cursor context has exited. Only attempt the remaining
                # queries on a fresh connection and cursor.

        return counts
