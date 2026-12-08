from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Optional

from ..domain.dates import d2s, dt2s, s2dt, to_date
from ..domain.models import DailyGoal, GoalKind, GoalStatus, MonthlyGoal
from .base import Repository


def _daily(r: sqlite3.Row) -> DailyGoal:
    return DailyGoal(r["id"], GoalKind(r["kind"]), r["weekday"], to_date(r["goal_date"]),
                     to_date(r["start_date"]), to_date(r["end_date"]), r["target_minutes"],
                     GoalStatus(r["status"]), s2dt(r["created_at"]), s2dt(r["completed_at"]))


def _monthly(r: sqlite3.Row) -> MonthlyGoal:
    return MonthlyGoal(r["id"], r["year"], r["month"], r["target_minutes"], GoalStatus(r["status"]),
                       s2dt(r["created_at"]), s2dt(r["completed_at"]))


class GoalRepository(Repository):
    # ------------------------------------------------------------------ diárias
    def insert_recurring(self, weekday: int, minutes: int, start: date, now: datetime) -> int:
        return self.db.execute(
            "INSERT INTO daily_goals (kind, weekday, start_date, target_minutes, status, created_at) "
            "VALUES ('recorrente', ?, ?, ?, 'ativa', ?)", (weekday, d2s(start), minutes, dt2s(now))).lastrowid

    def insert_exception(self, goal_date: date, minutes: int, now: datetime) -> int:
        return self.db.execute(
            "INSERT INTO daily_goals (kind, goal_date, target_minutes, status, created_at) "
            "VALUES ('excepcional', ?, ?, 'ativa', ?)", (d2s(goal_date), minutes, dt2s(now))).lastrowid

    def get_daily(self, gid: int) -> Optional[DailyGoal]:
        r = self.db.query_one("SELECT * FROM daily_goals WHERE id = ?", (gid,))
        return _daily(r) if r else None

    def list_daily(self) -> list[DailyGoal]:
        return [_daily(r) for r in self.db.query_all(
            "SELECT * FROM daily_goals ORDER BY kind, weekday, goal_date, id")]

    def conclude_recurring(self, gid: int, end_date: date, now: datetime) -> None:
        self.db.execute("UPDATE daily_goals SET status = 'concluida', end_date = ?, completed_at = ? WHERE id = ?",
                        (d2s(end_date), dt2s(now), gid))

    def conclude_exception(self, gid: int, now: datetime) -> None:
        self.db.execute("UPDATE daily_goals SET status = 'concluida', completed_at = ? WHERE id = ?",
                        (dt2s(now), gid))

    def delete_daily(self, gid: int) -> None:
        self.db.execute("DELETE FROM daily_goals WHERE id = ?", (gid,))

    # ------------------------------------------------------------------ mensais
    def insert_monthly(self, year: int, month: int, minutes: int, now: datetime) -> int:
        return self.db.execute(
            "INSERT INTO monthly_goals (year, month, target_minutes, status, created_at) VALUES (?, ?, ?, 'ativa', ?)",
            (year, month, minutes, dt2s(now))).lastrowid

    def get_monthly(self, gid: int) -> Optional[MonthlyGoal]:
        r = self.db.query_one("SELECT * FROM monthly_goals WHERE id = ?", (gid,))
        return _monthly(r) if r else None

    def get_monthly_for(self, year: int, month: int) -> Optional[MonthlyGoal]:
        r = self.db.query_one("SELECT * FROM monthly_goals WHERE year = ? AND month = ?", (year, month))
        return _monthly(r) if r else None

    def list_monthly(self) -> list[MonthlyGoal]:
        return [_monthly(r) for r in self.db.query_all("SELECT * FROM monthly_goals ORDER BY year DESC, month DESC")]

    def conclude_monthly(self, gid: int, now: datetime) -> None:
        self.db.execute("UPDATE monthly_goals SET status = 'concluida', completed_at = ? WHERE id = ?",
                        (dt2s(now), gid))

    def delete_monthly(self, gid: int) -> None:
        self.db.execute("DELETE FROM monthly_goals WHERE id = ?", (gid,))
