"""Metas diárias (recorrentes e excepcionais) e mensais."""
from __future__ import annotations

import sqlite3
from datetime import date
from typing import Optional, Sequence, Union

from ..domain import goals as policy
from ..domain.clock import Clock
from ..domain.dates import WEEKDAYS_PT, date_range, month_bounds
from ..domain.errors import BusinessRuleError, NotFoundError, ValidationError
from ..domain.evaluation import DayRecord
from ..domain.models import DailyGoal, DayGoalStatus, GoalKind, GoalStatus, MonthlyGoal
from ..infrastructure.database import Database
from ..persistence.goal_repo import GoalRepository
from ..persistence.study_repo import StudyRepository
from .events import EventBus, Topics


class GoalService:
    def __init__(self, db: Database, repo: GoalRepository, study: StudyRepository, clock: Clock, events: EventBus):
        self.db, self.repo, self.study, self.clock, self.events = db, repo, study, clock, events

    def _changed(self) -> None:
        self.events.publish(Topics.GOALS)

    # ------------------------------------------------------------- metas diárias
    def create_recurring(self, weekdays: Union[int, Sequence[int]], minutes: int,
                         start_date: Optional[date] = None) -> list[DailyGoal]:
        days = [weekdays] if isinstance(weekdays, int) else list(weekdays)
        if not days:
            raise ValidationError("Selecione ao menos um dia da semana.")
        minutes = policy.validate_minutes(minutes)
        today = self.clock.today()
        start = start_date or today
        if start < today:
            raise ValidationError("A meta recorrente não pode começar no passado.")
        existing = [g for g in self.repo.list_daily() if g.kind == GoalKind.RECORRENTE]
        for wd in days:
            if wd not in range(7):
                raise ValidationError("Dia da semana inválido.")
            for g in existing:
                if g.weekday == wd and (g.end_date is None or g.end_date >= start):
                    raise BusinessRuleError(
                        f"Já existe meta recorrente para {WEEKDAYS_PT[wd]} neste período. "
                        "Exclua-a (ou conclua-a) antes de cadastrar outra.")
        created: list[DailyGoal] = []
        now = self.clock.now()
        with self.db.transaction():
            for wd in days:
                created.append(self.repo.get_daily(self.repo.insert_recurring(wd, minutes, start, now)))
        self._changed()
        return created

    def create_exception(self, goal_date: date, minutes: int) -> DailyGoal:
        minutes = policy.validate_minutes(minutes)
        if goal_date < self.clock.today():
            raise ValidationError("A meta excepcional não pode ser criada para uma data passada.")
        try:
            gid = self.repo.insert_exception(goal_date, minutes, self.clock.now())
        except sqlite3.IntegrityError:
            raise BusinessRuleError("Já existe uma meta excepcional para essa data. Exclua-a antes.")
        self._changed()
        return self.repo.get_daily(gid)

    def get_daily(self, gid: int) -> DailyGoal:
        g = self.repo.get_daily(gid)
        if g is None:
            raise NotFoundError("Meta não encontrada.")
        return g

    def complete_daily(self, gid: int) -> DailyGoal:
        g = self.get_daily(gid)
        today = self.clock.today()
        if g.status == GoalStatus.CONCLUIDA:
            raise BusinessRuleError("A meta já está concluída.")
        if g.kind == GoalKind.RECORRENTE:
            if g.start_date > today:
                raise BusinessRuleError("A meta ainda não começou; exclua-a se não for mais necessária.")
            self.repo.conclude_recurring(gid, today, self.clock.now())
        else:
            if g.goal_date > today:
                raise BusinessRuleError("Só é possível concluir a meta a partir da data dela.")
            self.repo.conclude_exception(gid, self.clock.now())
        self._changed()
        return self.get_daily(gid)

    def delete_daily(self, gid: int) -> None:
        self.get_daily(gid)
        self.repo.delete_daily(gid)
        self._changed()

    def list_daily(self) -> list[DailyGoal]:
        return self.repo.list_daily()

    # -------------------------------------------------------------- metas mensais
    def create_monthly(self, year: int, month: int, minutes: int) -> MonthlyGoal:
        try:
            minutes = int(minutes)
        except (TypeError, ValueError):
            raise ValidationError("Informe uma duração válida.")
        if minutes <= 0:
            raise ValidationError("A meta mensal deve ser maior que zero.")
        if not 1 <= month <= 12:
            raise ValidationError("Mês inválido.")
        today = self.clock.today()
        if (year, month) < (today.year, today.month):
            raise ValidationError("Não é possível criar meta para um mês que já passou.")
        try:
            gid = self.repo.insert_monthly(year, month, minutes, self.clock.now())
        except sqlite3.IntegrityError:
            raise BusinessRuleError("Já existe meta para esse mês. Exclua-a antes de cadastrar outra.")
        self._changed()
        return self.repo.get_monthly(gid)

    def get_monthly(self, gid: int) -> MonthlyGoal:
        g = self.repo.get_monthly(gid)
        if g is None:
            raise NotFoundError("Meta mensal não encontrada.")
        return g

    def complete_monthly(self, gid: int) -> MonthlyGoal:
        g = self.get_monthly(gid)
        if g.status == GoalStatus.CONCLUIDA:
            raise BusinessRuleError("A meta já está concluída.")
        self.repo.conclude_monthly(gid, self.clock.now())
        self._changed()
        return self.get_monthly(gid)

    def delete_monthly(self, gid: int) -> None:
        self.get_monthly(gid)
        self.repo.delete_monthly(gid)
        self._changed()

    def list_monthly(self) -> list[MonthlyGoal]:
        return self.repo.list_monthly()

    # ----------------------------------------------------------------- consultas
    def goal_for(self, day: date) -> Optional[DailyGoal]:
        return policy.applicable_goal(day, self.repo.list_daily())

    def target_seconds_for(self, day: date) -> Optional[int]:
        g = self.goal_for(day)
        return g.target_seconds if g else None

    def day_status(self, day: date) -> DayGoalStatus:
        return policy.daily_status(day, self.clock.today(), self.target_seconds_for(day),
                                   self.study.total_seconds(day, day))

    def day_records(self, start: date, end: date) -> list[DayRecord]:
        """Meta e tempo estudado de cada dia — cada dia é julgado isoladamente."""
        goals = self.repo.list_daily()
        studied = self.study.seconds_by_day(start, end)
        out = []
        for d in date_range(start, end):
            g = policy.applicable_goal(d, goals)
            out.append(DayRecord(d, g.target_seconds if g else None, studied.get(d, 0)))
        return out

    def monthly_progress(self, year: int, month: int) -> Optional[policy.MonthlyProgress]:
        goal = self.repo.get_monthly_for(year, month)
        if goal is None:
            return None
        first, last = month_bounds(year, month)
        studied = self.study.total_seconds(first, last)
        return policy.monthly_progress(year, month, goal.target_minutes, studied, self.clock.today())

    def monthly_at_risk(self, year: int, month: int) -> bool:
        prog = self.monthly_progress(year, month)
        return bool(prog) and policy.monthly_at_risk(prog, year, month, self.clock.today())
