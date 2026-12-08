from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Optional

from ..domain.dates import d2s, dt2s, s2dt, to_date
from ..domain.models import Objective, ObjectiveStatus, PlanMode, PlanStatus, WeeklyPlan
from .base import Repository


def _plan(r: sqlite3.Row) -> WeeklyPlan:
    return WeeklyPlan(r["id"], r["theme"], r["description"], to_date(r["start_date"]), to_date(r["end_date"]),
                      PlanMode(r["mode"]), PlanStatus(r["status"]), s2dt(r["finalized_at"]))


def _obj(r: sqlite3.Row) -> Objective:
    return Objective(r["id"], r["plan_id"], r["title"], r["description"], float(r["weight"]),
                     to_date(r["deadline"]), ObjectiveStatus(r["status"]), bool(r["is_mandatory"]),
                     s2dt(r["completed_at"]), bool(r["completed_late"]), s2dt(r["closed_at"]))


class PlanRepository(Repository):
    # ------------------------------------------------------------- planejamentos
    def insert_plan(self, theme: str, description: str, start: date, end: date, mode: PlanMode,
                    now: datetime) -> int:
        return self.db.execute(
            "INSERT INTO weekly_plans (theme, description, start_date, end_date, mode, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'ativo', ?)",
            (theme, description, d2s(start), d2s(end), mode.value, dt2s(now))).lastrowid

    def update_plan(self, pid: int, theme: str, description: str, start: date, end: date) -> None:
        self.db.execute("UPDATE weekly_plans SET theme = ?, description = ?, start_date = ?, end_date = ? WHERE id = ?",
                        (theme, description, d2s(start), d2s(end), pid))

    def finalize_plan(self, pid: int, now: datetime) -> None:
        self.db.execute("UPDATE weekly_plans SET status = 'finalizado', finalized_at = ? WHERE id = ?",
                        (dt2s(now), pid))

    def delete_plan(self, pid: int) -> None:
        self.db.execute("DELETE FROM weekly_plans WHERE id = ?", (pid,))

    def get_plan(self, pid: int) -> Optional[WeeklyPlan]:
        r = self.db.query_one("SELECT * FROM weekly_plans WHERE id = ?", (pid,))
        return _plan(r) if r else None

    def get_active_plan(self) -> Optional[WeeklyPlan]:
        r = self.db.query_one("SELECT * FROM weekly_plans WHERE status = 'ativo'")
        return _plan(r) if r else None

    def list_plans(self) -> list[WeeklyPlan]:
        return [_plan(r) for r in self.db.query_all(
            "SELECT * FROM weekly_plans ORDER BY (status = 'ativo') DESC, start_date DESC, id DESC")]

    # ----------------------------------------------------------------- objetivos
    def insert_objective(self, plan_id: int, title: str, description: str, weight: float, deadline: date,
                         mandatory: bool, now: datetime) -> int:
        return self.db.execute(
            "INSERT INTO objectives (plan_id, title, description, weight, deadline, status, is_mandatory, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'pendente', ?, ?)",
            (plan_id, title, description, weight, d2s(deadline), int(mandatory), dt2s(now))).lastrowid

    def update_objective(self, oid: int, title: str, description: str, weight: float, deadline: date) -> None:
        self.db.execute("UPDATE objectives SET title = ?, description = ?, weight = ?, deadline = ? WHERE id = ?",
                        (title, description, weight, d2s(deadline), oid))

    def complete_objective(self, oid: int, now: datetime, late: bool) -> None:
        self.db.execute("UPDATE objectives SET status = 'concluido', completed_at = ?, completed_late = ? WHERE id = ?",
                        (dt2s(now), int(late), oid))

    def close_objectives_before(self, plan_id: Optional[int], cutoff: date, now: datetime) -> int:
        """Encerra (no estado em que estão) objetivos pendentes com prazo anterior a `cutoff`."""
        sql = ("UPDATE objectives SET closed_at = ? WHERE status = 'pendente' AND closed_at IS NULL "
               "AND deadline < ?")
        params: list = [dt2s(now), d2s(cutoff)]
        if plan_id is not None:
            sql += " AND plan_id = ?"
            params.append(plan_id)
        return self.db.execute(sql, params).rowcount

    def close_pending_of_plan(self, plan_id: int, now: datetime) -> int:
        return self.db.execute("UPDATE objectives SET closed_at = ? WHERE plan_id = ? AND status = 'pendente' "
                               "AND closed_at IS NULL", (dt2s(now), plan_id)).rowcount

    def delete_objective(self, oid: int) -> None:
        self.db.execute("DELETE FROM objectives WHERE id = ?", (oid,))

    def get_objective(self, oid: int) -> Optional[Objective]:
        r = self.db.query_one("SELECT * FROM objectives WHERE id = ?", (oid,))
        return _obj(r) if r else None

    def list_objectives(self, plan_id: int) -> list[Objective]:
        return [_obj(r) for r in self.db.query_all(
            "SELECT * FROM objectives WHERE plan_id = ? ORDER BY deadline, id", (plan_id,))]

    def objectives_due_between(self, start: date, end: date) -> list[tuple[Objective, str]]:
        rows = self.db.query_all(
            "SELECT o.*, p.theme AS plan_theme FROM objectives o JOIN weekly_plans p ON p.id = o.plan_id "
            "WHERE o.deadline BETWEEN ? AND ? ORDER BY o.deadline, o.id", (d2s(start), d2s(end)))
        return [(_obj(r), r["plan_theme"]) for r in rows]

    def pending_objectives(self) -> list[tuple[Objective, str]]:
        rows = self.db.query_all(
            "SELECT o.*, p.theme AS plan_theme FROM objectives o JOIN weekly_plans p ON p.id = o.plan_id "
            "WHERE o.status = 'pendente' ORDER BY o.deadline, o.id")
        return [(_obj(r), r["plan_theme"]) for r in rows]

    def all_objectives(self) -> list[Objective]:
        return [_obj(r) for r in self.db.query_all("SELECT * FROM objectives ORDER BY deadline, id")]
