"""Calendário mensal/semanal e detalhe do dia."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from ..domain.clock import Clock
from ..domain.dates import date_range, month_bounds, week_bounds
from ..domain.models import (DayGoalStatus, Objective, Project, Requirement, StudyEntry)
from ..domain import planning as plan_rules
from .goal_service import GoalService
from ..persistence.plan_repo import PlanRepository
from ..persistence.project_repo import ProjectRepository
from ..persistence.study_repo import StudyRepository


@dataclass
class DayCell:
    day: date
    studied_seconds: int
    target_seconds: Optional[int]
    status: DayGoalStatus
    deadlines: int            # objetivos + projetos + requisitos com prazo no dia


@dataclass
class DayDetail:
    day: date
    entries: list
    studied_seconds: int
    target_seconds: Optional[int]
    status: DayGoalStatus
    objectives: list = field(default_factory=list)      # (Objective, tema, resultado)
    projects: list = field(default_factory=list)
    requirements: list = field(default_factory=list)


class CalendarService:
    def __init__(self, goals: GoalService, study: StudyRepository, plans: PlanRepository,
                 projects: ProjectRepository, clock: Clock):
        self.goals, self.study, self.plans, self.projects, self.clock = goals, study, plans, projects, clock

    def _cells(self, start: date, end: date) -> list[DayCell]:
        today = self.clock.today()
        records = {r.date: r for r in self.goals.day_records(start, end)}
        studied = self.study.seconds_by_day(start, end)
        counts: dict[date, int] = {}
        for o, _ in self.plans.objectives_due_between(start, end):
            counts[o.deadline] = counts.get(o.deadline, 0) + 1
        for p in self.projects.projects_due_between(start, end):
            counts[p.due_date] = counts.get(p.due_date, 0) + 1
        for r in self.projects.requirements_due_between(start, end):
            counts[r.due_date] = counts.get(r.due_date, 0) + 1
        from ..domain.goals import daily_status
        out = []
        for d in date_range(start, end):
            rec = records[d]
            out.append(DayCell(d, studied.get(d, 0), rec.target_seconds,
                               daily_status(d, today, rec.target_seconds, studied.get(d, 0)), counts.get(d, 0)))
        return out

    def month(self, year: int, month: int) -> list[DayCell]:
        first, last = month_bounds(year, month)
        return self._cells(first, last)

    def month_grid(self, year: int, month: int) -> list[list[Optional[DayCell]]]:
        """Matriz de semanas (seg..dom); células fora do mês = None."""
        cells = {c.day: c for c in self.month(year, month)}
        first, last = month_bounds(year, month)
        start = first - timedelta(days=first.weekday())
        end = last + timedelta(days=6 - last.weekday())
        weeks, row = [], []
        for d in date_range(start, end):
            row.append(cells.get(d))
            if len(row) == 7:
                weeks.append(row)
                row = []
        return weeks

    def week(self, ref: date) -> list[DayCell]:
        start, end = week_bounds(ref)
        return self._cells(start, end)

    def day_detail(self, day: date) -> DayDetail:
        today = self.clock.today()
        cell = self._cells(day, day)[0]
        entries = self.study.search(day, day)
        objs = [(o, theme, plan_rules.outcome(o, today)) for o, theme in self.plans.objectives_due_between(day, day)]
        return DayDetail(day, entries, cell.studied_seconds, cell.target_seconds, cell.status, objs,
                         self.projects.projects_due_between(day, day),
                         self.projects.requirements_due_between(day, day))
