from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Optional

from ..domain.dates import d2s, dt2s, s2dt, to_date
from ..domain.models import AppNotification
from .base import Repository


def _n(r: sqlite3.Row) -> AppNotification:
    return AppNotification(r["id"], r["kind"], to_date(r["ref_date"]), r["message"],
                           s2dt(r["created_at"]), bool(r["read"]))


class NotificationRepository(Repository):
    def exists(self, kind: str, ref_date: date) -> bool:
        return self.db.query_one("SELECT 1 FROM notification_log WHERE kind = ? AND ref_date = ?",
                                 (kind, d2s(ref_date))) is not None

    def insert(self, kind: str, ref_date: date, message: str, now: datetime) -> Optional[int]:
        cur = self.db.execute(
            "INSERT OR IGNORE INTO notification_log (kind, ref_date, message, created_at) VALUES (?, ?, ?, ?)",
            (kind, d2s(ref_date), message, dt2s(now)))
        return cur.lastrowid if cur.rowcount else None

    def list_recent(self, limit: int = 100) -> list[AppNotification]:
        return [_n(r) for r in self.db.query_all(
            "SELECT * FROM notification_log ORDER BY created_at DESC, id DESC LIMIT ?", (limit,))]

    def unread_count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM notification_log WHERE read = 0", (), 0))

    def mark_all_read(self) -> None:
        self.db.execute("UPDATE notification_log SET read = 1 WHERE read = 0")

    def mark_read(self, nid: int) -> None:
        self.db.execute("UPDATE notification_log SET read = 1 WHERE id = ?", (nid,))
