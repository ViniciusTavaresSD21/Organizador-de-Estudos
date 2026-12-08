from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Optional

from ..domain.dates import d2s, dt2s, s2dt, to_date
from ..domain.models import ActiveSession, Category, SessionState, StudyEntry
from .base import Repository

_ENTRY_SELECT = """
SELECT e.*, c.name AS category_name, p.name AS project_name, d.name AS discipline_name
FROM study_entries e
JOIN categories c ON c.id = e.category_id
LEFT JOIN projects p ON p.id = e.project_id
LEFT JOIN disciplines d ON d.id = e.discipline_id
"""


def _entry(r: sqlite3.Row) -> StudyEntry:
    return StudyEntry(
        id=r["id"], title=r["title"], description=r["description"], content=r["content"],
        category_id=r["category_id"], category_name=r["category_name"],
        project_id=r["project_id"], project_name=r["project_name"],
        discipline_id=r["discipline_id"], discipline_name=r["discipline_name"],
        started_at=s2dt(r["started_at"]), ended_at=s2dt(r["ended_at"]),
        study_date=to_date(r["study_date"]), duration_seconds=r["duration_seconds"])


class StudyRepository(Repository):
    # ------------------------------------------------------------- categorias
    def list_categories(self) -> list[Category]:
        rows = self.db.query_all("SELECT * FROM categories ORDER BY is_default DESC, name COLLATE NOCASE")
        return [Category(r["id"], r["name"], r["color"], bool(r["is_default"])) for r in rows]

    def get_category(self, category_id: int) -> Optional[Category]:
        r = self.db.query_one("SELECT * FROM categories WHERE id = ?", (category_id,))
        return Category(r["id"], r["name"], r["color"], bool(r["is_default"])) if r else None

    def add_category(self, name: str, color: Optional[str]) -> int:
        cur = self.db.execute("INSERT INTO categories (name, color, is_default) VALUES (?, ?, 0)", (name, color))
        return cur.lastrowid

    def delete_category(self, category_id: int) -> None:
        self.db.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    def category_usage(self, category_id: int) -> int:
        return self.db.scalar("SELECT COUNT(*) FROM study_entries WHERE category_id = ?", (category_id,), 0)

    # ---------------------------------------------------------- sessão ativa
    def get_active(self) -> Optional[ActiveSession]:
        r = self.db.query_one("SELECT * FROM active_session WHERE id = 1")
        if r is None:
            return None
        return ActiveSession(SessionState(r["state"]), s2dt(r["started_at"]), float(r["accumulated_seconds"]),
                             s2dt(r["running_since"]), s2dt(r["heartbeat_at"]))

    def insert_active(self, s: ActiveSession) -> None:
        # id = 1 + PRIMARY KEY: o próprio banco impede duas sessões simultâneas.
        self.db.execute(
            "INSERT INTO active_session (id, state, started_at, accumulated_seconds, running_since, heartbeat_at) "
            "VALUES (1, ?, ?, ?, ?, ?)",
            (s.state.value, dt2s(s.started_at), s.accumulated_seconds, dt2s(s.running_since), dt2s(s.heartbeat_at)))

    def update_active(self, s: ActiveSession) -> None:
        self.db.execute(
            "UPDATE active_session SET state = ?, accumulated_seconds = ?, running_since = ?, heartbeat_at = ? "
            "WHERE id = 1",
            (s.state.value, s.accumulated_seconds, dt2s(s.running_since), dt2s(s.heartbeat_at)))

    def delete_active(self) -> None:
        self.db.execute("DELETE FROM active_session WHERE id = 1")

    # ---------------------------------------------------------------- registros
    def insert_entry(self, *, title: str, description: str, content: str, category_id: int,
                     project_id: Optional[int], discipline_id: Optional[int], started_at: datetime,
                     ended_at: datetime, duration_seconds: int, now: datetime) -> int:
        cur = self.db.execute(
            "INSERT INTO study_entries (title, description, content, category_id, project_id, discipline_id, "
            "started_at, ended_at, study_date, duration_seconds, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (title, description, content, category_id, project_id, discipline_id,
             dt2s(started_at), dt2s(ended_at), d2s(ended_at.date()), duration_seconds, dt2s(now), dt2s(now)))
        return cur.lastrowid

    def get_entry(self, entry_id: int) -> Optional[StudyEntry]:
        r = self.db.query_one(_ENTRY_SELECT + " WHERE e.id = ?", (entry_id,))
        return _entry(r) if r else None

    def update_entry_info(self, entry_id: int, *, title: str, description: str, content: str,
                          category_id: int, project_id: Optional[int], discipline_id: Optional[int],
                          now: datetime) -> None:
        # Só colunas informativas: horário/duração são protegidos por trigger.
        self.db.execute(
            "UPDATE study_entries SET title = ?, description = ?, content = ?, category_id = ?, "
            "project_id = ?, discipline_id = ?, updated_at = ? WHERE id = ?",
            (title, description, content, category_id, project_id, discipline_id, dt2s(now), entry_id))

    def search(self, start: Optional[date] = None, end: Optional[date] = None, *,
               category_id: Optional[int] = None, project_id: Optional[int] = None,
               discipline_id: Optional[int] = None) -> list[StudyEntry]:
        where, params = [], []
        if start:
            where.append("e.study_date >= ?"); params.append(d2s(start))
        if end:
            where.append("e.study_date <= ?"); params.append(d2s(end))
        if category_id:
            where.append("e.category_id = ?"); params.append(category_id)
        if project_id:
            where.append("e.project_id = ?"); params.append(project_id)
        if discipline_id:
            where.append("e.discipline_id = ?"); params.append(discipline_id)
        sql = _ENTRY_SELECT + (" WHERE " + " AND ".join(where) if where else "") + \
            " ORDER BY e.ended_at DESC, e.id DESC"
        return [_entry(r) for r in self.db.query_all(sql, params)]

    # ------------------------------------------------------------- agregações
    def seconds_by_day(self, start: date, end: date) -> dict[date, int]:
        rows = self.db.query_all(
            "SELECT study_date, SUM(duration_seconds) AS s FROM study_entries "
            "WHERE study_date BETWEEN ? AND ? GROUP BY study_date", (d2s(start), d2s(end)))
        return {to_date(r["study_date"]): int(r["s"]) for r in rows}

    def total_seconds(self, start: Optional[date] = None, end: Optional[date] = None) -> int:
        sql, params = "SELECT SUM(duration_seconds) FROM study_entries", []
        if start and end:
            sql += " WHERE study_date BETWEEN ? AND ?"
            params = [d2s(start), d2s(end)]
        return int(self.db.scalar(sql, params, 0))

    def seconds_grouped(self, column: str, start: Optional[date] = None,
                        end: Optional[date] = None) -> list[tuple[Optional[int], str, int, int]]:
        """column: category | project | discipline  ->  (id, nome, segundos, nº de registros)"""
        table = {"category": ("categories", "category_id"), "project": ("projects", "project_id"),
                 "discipline": ("disciplines", "discipline_id")}[column]
        where, params = "", []
        if start and end:
            where, params = "WHERE e.study_date BETWEEN ? AND ?", [d2s(start), d2s(end)]
        rows = self.db.query_all(
            f"SELECT t.id AS id, COALESCE(t.name, 'Sem vínculo') AS name, SUM(e.duration_seconds) AS s, "
            f"COUNT(*) AS n FROM study_entries e LEFT JOIN {table[0]} t ON t.id = e.{table[1]} "
            f"{where} GROUP BY t.id ORDER BY s DESC", params)
        return [(r["id"], r["name"], int(r["s"]), int(r["n"])) for r in rows]

    def count_entries(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM study_entries", (), 0))

    def first_study_date(self) -> Optional[date]:
        return to_date(self.db.scalar("SELECT MIN(study_date) FROM study_entries"))
