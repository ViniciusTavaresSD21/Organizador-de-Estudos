"""Registros acadêmicos: somente armazenamento. Sem médias, aprovação ou avaliação."""
from __future__ import annotations

import re
import sqlite3
from datetime import date
from typing import Optional

from ..domain.clock import Clock
from ..domain.errors import BusinessRuleError, NotFoundError, ValidationError
from ..domain.models import (ClassSchedule, Course, Discipline, Grade, GradingPeriod, PeriodKind, Teacher)
from ..infrastructure.database import Database
from ..persistence.academic_repo import AcademicRepository
from .events import EventBus, Topics

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class AcademicService:
    def __init__(self, db: Database, repo: AcademicRepository, clock: Clock, events: EventBus):
        self.db, self.repo, self.clock, self.events = db, repo, clock, events

    def _changed(self) -> None:
        self.events.publish(Topics.ACADEMIC)

    @staticmethod
    def _req(text: str, msg: str) -> str:
        text = (text or "").strip()
        if not text:
            raise ValidationError(msg)
        return text

    # ------------------------------------------------------------------- cursos
    def create_course(self, name: str, institution: str = "", description: str = "", period: str = "") -> Course:
        cid = self.repo.insert_course(self._req(name, "Informe o nome do curso."), (institution or "").strip(),
                                      (description or "").strip(), (period or "").strip())
        self._changed()
        return self.repo.get_course(cid)

    def update_course(self, cid: int, name: str, institution: str, description: str, period: str) -> Course:
        self.get_course(cid)
        self.repo.update_course(cid, self._req(name, "Informe o nome do curso."), (institution or "").strip(),
                                (description or "").strip(), (period or "").strip())
        self._changed()
        return self.repo.get_course(cid)

    def get_course(self, cid: int) -> Course:
        c = self.repo.get_course(cid)
        if c is None:
            raise NotFoundError("Curso não encontrado.")
        return c

    def delete_course(self, cid: int) -> None:
        """Disciplinas do curso permanecem (sem curso)."""
        self.get_course(cid)
        self.repo.delete_course(cid)
        self._changed()

    def list_courses(self) -> list[Course]:
        return self.repo.list_courses()

    # -------------------------------------------------------------- professores
    def create_teacher(self, name: str, email: str = "", notes: str = "") -> Teacher:
        try:
            tid = self.repo.insert_teacher(self._req(name, "Informe o nome do professor."),
                                           (email or "").strip(), (notes or "").strip())
        except sqlite3.IntegrityError:
            raise ValidationError("Já existe um professor com esse nome.")
        self._changed()
        return next(t for t in self.repo.list_teachers() if t.id == tid)

    def update_teacher(self, tid: int, name: str, email: str, notes: str) -> Teacher:
        try:
            self.repo.update_teacher(tid, self._req(name, "Informe o nome do professor."),
                                     (email or "").strip(), (notes or "").strip())
        except sqlite3.IntegrityError:
            raise ValidationError("Já existe um professor com esse nome.")
        self._changed()
        return next(t for t in self.repo.list_teachers() if t.id == tid)

    def delete_teacher(self, tid: int) -> None:
        self.repo.delete_teacher(tid)
        self._changed()

    def list_teachers(self) -> list[Teacher]:
        return self.repo.list_teachers()

    # -------------------------------------------------------------- disciplinas
    @staticmethod
    def _check_schedules(schedules) -> list[tuple[int, str, str, str]]:
        out = []
        for s in schedules or []:
            weekday, start, end, room = s
            if weekday not in range(7):
                raise ValidationError("Dia da semana inválido no horário.")
            if not (_TIME.match(start or "") and _TIME.match(end or "")):
                raise ValidationError("Horário inválido. Use HH:MM.")
            if end <= start:
                raise ValidationError("O horário final deve ser depois do inicial.")
            out.append((weekday, start, end, (room or "").strip()))
        return out

    def _check_discipline(self, course_id, name, workload, teacher_id) -> str:
        name = self._req(name, "Informe o nome da disciplina.")
        if workload is not None and workload < 0:
            raise ValidationError("A carga horária não pode ser negativa.")
        if course_id and self.repo.get_course(course_id) is None:
            raise ValidationError("Curso inexistente.")
        if teacher_id and not any(t.id == teacher_id for t in self.repo.list_teachers()):
            raise ValidationError("Professor inexistente.")
        return name

    def create_discipline(self, name: str, course_id: Optional[int] = None, description: str = "",
                          workload_hours: Optional[float] = None, teacher_id: Optional[int] = None,
                          schedules=None) -> Discipline:
        name = self._check_discipline(course_id, name, workload_hours, teacher_id)
        sched = self._check_schedules(schedules)
        with self.db.transaction():
            did = self.repo.insert_discipline(course_id, name, (description or "").strip(), workload_hours, teacher_id)
            self.repo.replace_schedules(did, sched)
        self._changed()
        return self.repo.get_discipline(did)

    def update_discipline(self, did: int, name: str, course_id: Optional[int], description: str,
                          workload_hours: Optional[float], teacher_id: Optional[int], schedules=None) -> Discipline:
        self.get_discipline(did)
        name = self._check_discipline(course_id, name, workload_hours, teacher_id)
        sched = self._check_schedules(schedules)
        with self.db.transaction():
            self.repo.update_discipline(did, course_id, name, (description or "").strip(), workload_hours, teacher_id)
            self.repo.replace_schedules(did, sched)
        self._changed()
        return self.repo.get_discipline(did)

    def get_discipline(self, did: int) -> Discipline:
        d = self.repo.get_discipline(did)
        if d is None:
            raise NotFoundError("Disciplina não encontrada.")
        return d

    def delete_discipline(self, did: int) -> None:
        """Remove também as notas da disciplina (cascata). A interface confirma antes."""
        self.get_discipline(did)
        self.repo.delete_discipline(did)
        self._changed()
        self.events.publish(Topics.STUDY)

    def list_disciplines(self, course_id: Optional[int] = None) -> list[Discipline]:
        return self.repo.list_disciplines(course_id)

    def schedules(self, did: Optional[int] = None) -> list[ClassSchedule]:
        return self.repo.list_schedules(did)

    # ------------------------------------------------------------------ períodos
    def create_period(self, name: str, kind: PeriodKind = PeriodKind.OUTRO) -> GradingPeriod:
        try:
            pid = self.repo.insert_period(self._req(name, "Informe o nome do período."), kind)
        except sqlite3.IntegrityError:
            raise ValidationError("Já existe um período com esse nome.")
        self._changed()
        return self.repo.get_period(pid)

    def delete_period(self, pid: int) -> None:
        self.repo.delete_period(pid)
        self._changed()

    def list_periods(self) -> list[GradingPeriod]:
        return self.repo.list_periods()

    # -------------------------------------------------------------------- notas
    def _check_grade(self, value, discipline_id, period_id, grade_date):
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValidationError("Informe um valor numérico para a nota.")
        if value < 0:
            raise ValidationError("A nota não pode ser negativa.")
        disc = self.repo.get_discipline(discipline_id) if discipline_id else None
        if disc is None:
            raise ValidationError("Selecione uma disciplina.")
        if period_id and self.repo.get_period(period_id) is None:
            raise ValidationError("Período inexistente.")
        if grade_date is None:
            raise ValidationError("Informe a data da nota.")
        return value, disc

    def create_grade(self, value: float, discipline_id: int, period_id: Optional[int] = None,
                     grade_date: Optional[date] = None, notes: str = "", course_id: Optional[int] = None) -> Grade:
        value, disc = self._check_grade(value, discipline_id, period_id, grade_date or self.clock.today())
        gid = self.repo.insert_grade(value, discipline_id, course_id or disc.course_id, period_id,
                                     grade_date or self.clock.today(), (notes or "").strip())
        self._changed()
        return self.repo.get_grade(gid)

    def update_grade(self, gid: int, value: float, discipline_id: int, period_id: Optional[int],
                     grade_date: date, notes: str, course_id: Optional[int] = None) -> Grade:
        if self.repo.get_grade(gid) is None:
            raise NotFoundError("Nota não encontrada.")
        value, disc = self._check_grade(value, discipline_id, period_id, grade_date)
        self.repo.update_grade(gid, value, discipline_id, course_id or disc.course_id, period_id, grade_date,
                               (notes or "").strip())
        self._changed()
        return self.repo.get_grade(gid)

    def delete_grade(self, gid: int) -> None:
        self.repo.delete_grade(gid)
        self._changed()

    def list_grades(self, course_id=None, discipline_id=None, period_id=None) -> list[Grade]:
        return self.repo.list_grades(course_id, discipline_id, period_id)
