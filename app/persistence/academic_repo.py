from __future__ import annotations

import sqlite3
from datetime import date
from typing import Optional

from ..domain.dates import d2s, to_date
from ..domain.models import (ClassSchedule, Course, Discipline, Grade, GradingPeriod, PeriodKind, Teacher)
from .base import Repository

_DISC_SELECT = ("SELECT d.*, c.name AS course_name, t.name AS teacher_name FROM disciplines d "
                "LEFT JOIN courses c ON c.id = d.course_id LEFT JOIN teachers t ON t.id = d.teacher_id")
_GRADE_SELECT = ("SELECT g.*, d.name AS discipline_name, c.name AS course_name, p.name AS period_name "
                 "FROM grades g JOIN disciplines d ON d.id = g.discipline_id "
                 "LEFT JOIN courses c ON c.id = g.course_id LEFT JOIN grading_periods p ON p.id = g.period_id")


def _course(r: sqlite3.Row) -> Course:
    return Course(r["id"], r["name"], r["institution"], r["description"], r["period"])


def _teacher(r: sqlite3.Row) -> Teacher:
    return Teacher(r["id"], r["name"], r["email"], r["notes"])


def _disc(r: sqlite3.Row) -> Discipline:
    return Discipline(r["id"], r["course_id"], r["course_name"], r["name"], r["description"],
                      r["workload_hours"], r["teacher_id"], r["teacher_name"])


def _grade(r: sqlite3.Row) -> Grade:
    return Grade(r["id"], float(r["value"]), r["discipline_id"], r["discipline_name"], r["course_id"],
                 r["course_name"], r["period_id"], r["period_name"], to_date(r["grade_date"]), r["notes"])


class AcademicRepository(Repository):
    # ------------------------------------------------------------------ cursos
    def insert_course(self, name, institution, description, period) -> int:
        return self.db.execute("INSERT INTO courses (name, institution, description, period) VALUES (?, ?, ?, ?)",
                               (name, institution, description, period)).lastrowid

    def update_course(self, cid, name, institution, description, period) -> None:
        self.db.execute("UPDATE courses SET name = ?, institution = ?, description = ?, period = ? WHERE id = ?",
                        (name, institution, description, period, cid))

    def delete_course(self, cid: int) -> None:
        self.db.execute("DELETE FROM courses WHERE id = ?", (cid,))

    def get_course(self, cid: int) -> Optional[Course]:
        r = self.db.query_one("SELECT * FROM courses WHERE id = ?", (cid,))
        return _course(r) if r else None

    def list_courses(self) -> list[Course]:
        return [_course(r) for r in self.db.query_all("SELECT * FROM courses ORDER BY name COLLATE NOCASE")]

    # ------------------------------------------------------------- professores
    def insert_teacher(self, name, email, notes) -> int:
        return self.db.execute("INSERT INTO teachers (name, email, notes) VALUES (?, ?, ?)",
                               (name, email, notes)).lastrowid

    def update_teacher(self, tid, name, email, notes) -> None:
        self.db.execute("UPDATE teachers SET name = ?, email = ?, notes = ? WHERE id = ?", (name, email, notes, tid))

    def delete_teacher(self, tid: int) -> None:
        self.db.execute("DELETE FROM teachers WHERE id = ?", (tid,))

    def list_teachers(self) -> list[Teacher]:
        return [_teacher(r) for r in self.db.query_all("SELECT * FROM teachers ORDER BY name COLLATE NOCASE")]

    # ------------------------------------------------------------- disciplinas
    def insert_discipline(self, course_id, name, description, workload, teacher_id) -> int:
        return self.db.execute(
            "INSERT INTO disciplines (course_id, name, description, workload_hours, teacher_id) VALUES (?, ?, ?, ?, ?)",
            (course_id, name, description, workload, teacher_id)).lastrowid

    def update_discipline(self, did, course_id, name, description, workload, teacher_id) -> None:
        self.db.execute(
            "UPDATE disciplines SET course_id = ?, name = ?, description = ?, workload_hours = ?, teacher_id = ? "
            "WHERE id = ?", (course_id, name, description, workload, teacher_id, did))

    def delete_discipline(self, did: int) -> None:
        self.db.execute("DELETE FROM disciplines WHERE id = ?", (did,))

    def get_discipline(self, did: int) -> Optional[Discipline]:
        r = self.db.query_one(_DISC_SELECT + " WHERE d.id = ?", (did,))
        return _disc(r) if r else None

    def list_disciplines(self, course_id: Optional[int] = None) -> list[Discipline]:
        if course_id:
            rows = self.db.query_all(_DISC_SELECT + " WHERE d.course_id = ? ORDER BY d.name COLLATE NOCASE", (course_id,))
        else:
            rows = self.db.query_all(_DISC_SELECT + " ORDER BY d.name COLLATE NOCASE")
        return [_disc(r) for r in rows]

    def count_grades_of_discipline(self, did: int) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM grades WHERE discipline_id = ?", (did,), 0))

    def count_disciplines_of_course(self, cid: int) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM disciplines WHERE course_id = ?", (cid,), 0))

    # ---------------------------------------------------------------- horários
    def replace_schedules(self, did: int, schedules: list[tuple[int, str, str, str]]) -> None:
        self.db.execute("DELETE FROM class_schedules WHERE discipline_id = ?", (did,))
        for weekday, start, end, room in schedules:
            self.db.execute("INSERT INTO class_schedules (discipline_id, weekday, start_time, end_time, room) "
                            "VALUES (?, ?, ?, ?, ?)", (did, weekday, start, end, room))

    def list_schedules(self, did: Optional[int] = None) -> list[ClassSchedule]:
        sql, params = "SELECT * FROM class_schedules", []
        if did:
            sql += " WHERE discipline_id = ?"
            params = [did]
        rows = self.db.query_all(sql + " ORDER BY weekday, start_time", params)
        return [ClassSchedule(r["id"], r["discipline_id"], r["weekday"], r["start_time"], r["end_time"], r["room"])
                for r in rows]

    # ----------------------------------------------------------------- períodos
    def insert_period(self, name: str, kind: PeriodKind) -> int:
        return self.db.execute("INSERT INTO grading_periods (name, kind) VALUES (?, ?)", (name, kind.value)).lastrowid

    def delete_period(self, pid: int) -> None:
        self.db.execute("DELETE FROM grading_periods WHERE id = ?", (pid,))

    def list_periods(self) -> list[GradingPeriod]:
        return [GradingPeriod(r["id"], r["name"], PeriodKind(r["kind"])) for r in self.db.query_all(
            "SELECT * FROM grading_periods ORDER BY id")]

    def get_period(self, pid: int) -> Optional[GradingPeriod]:
        r = self.db.query_one("SELECT * FROM grading_periods WHERE id = ?", (pid,))
        return GradingPeriod(r["id"], r["name"], PeriodKind(r["kind"])) if r else None

    # ------------------------------------------------------------------- notas
    def insert_grade(self, value, discipline_id, course_id, period_id, grade_date: date, notes) -> int:
        return self.db.execute(
            "INSERT INTO grades (value, discipline_id, course_id, period_id, grade_date, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (value, discipline_id, course_id, period_id, d2s(grade_date), notes)).lastrowid

    def update_grade(self, gid, value, discipline_id, course_id, period_id, grade_date: date, notes) -> None:
        self.db.execute(
            "UPDATE grades SET value = ?, discipline_id = ?, course_id = ?, period_id = ?, grade_date = ?, notes = ? "
            "WHERE id = ?", (value, discipline_id, course_id, period_id, d2s(grade_date), notes, gid))

    def delete_grade(self, gid: int) -> None:
        self.db.execute("DELETE FROM grades WHERE id = ?", (gid,))

    def get_grade(self, gid: int) -> Optional[Grade]:
        r = self.db.query_one(_GRADE_SELECT + " WHERE g.id = ?", (gid,))
        return _grade(r) if r else None

    def list_grades(self, course_id: Optional[int] = None, discipline_id: Optional[int] = None,
                    period_id: Optional[int] = None) -> list[Grade]:
        where, params = [], []
        if course_id:
            where.append("g.course_id = ?"); params.append(course_id)
        if discipline_id:
            where.append("g.discipline_id = ?"); params.append(discipline_id)
        if period_id:
            where.append("g.period_id = ?"); params.append(period_id)
        sql = _GRADE_SELECT + (" WHERE " + " AND ".join(where) if where else "") + \
            " ORDER BY g.grade_date, g.id"
        return [_grade(r) for r in self.db.query_all(sql, params)]
