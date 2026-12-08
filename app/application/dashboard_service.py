"""Dados agregados do dashboard e mensagens de cobrança."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from ..domain import messages as msgs
from ..domain.clock import Clock
from ..domain.dates import fmt_hm, fmt_percent, month_bounds
from ..domain.goals import MonthlyProgress
from ..domain.models import DayGoalStatus, Objective, Project, ProjectStatus, Requirement
from ..domain import planning as plan_rules
from ..persistence.plan_repo import PlanRepository
from ..persistence.project_repo import ProjectRepository
from ..persistence.study_repo import StudyRepository
from .evaluation_service import EvaluationService
from .goal_service import GoalService
from .settings_service import SettingsService


@dataclass
class Deadline:
    kind: str          # objetivo | projeto | requisito
    title: str
    due: date
    context: str = ""
    overdue: bool = False


@dataclass
class DashboardData:
    today: date
    studied_today: int
    studied_month: int
    monthly_goal_minutes: Optional[int]
    monthly: Optional[MonthlyProgress]
    monthly_at_risk: bool
    today_target: Optional[int]
    today_status: DayGoalStatus
    last_days: list = field(default_factory=list)          # (data, estudado, meta, status) últimos 14 dias
    daily_met: int = 0
    daily_missed: int = 0
    pending_objectives: list = field(default_factory=list)
    overdue_objectives: int = 0
    running_projects: list = field(default_factory=list)   # (Project, ProgressInfo)
    deadlines: list = field(default_factory=list)
    evaluation: Optional[object] = None
    messages: list = field(default_factory=list)


class DashboardService:
    def __init__(self, goals: GoalService, study: StudyRepository, plans: PlanRepository, projects: ProjectRepository,
                 project_service, evaluation: EvaluationService, settings: SettingsService, clock: Clock,
                 rng: Optional[random.Random] = None):
        self.goals, self.study, self.plans, self.projects = goals, study, plans, projects
        self.project_service, self.evaluation, self.settings, self.clock = project_service, evaluation, settings, clock
        self.rng = rng or random.Random()

    # ------------------------------------------------------------------ prazos
    def upcoming_deadlines(self, days_ahead: int = 14) -> list[Deadline]:
        today = self.clock.today()
        end = today + timedelta(days=days_ahead)
        out: list[Deadline] = []
        for o, theme in self.plans.pending_objectives():
            if o.deadline <= end and o.closed_at is None:
                out.append(Deadline("objetivo", o.title, o.deadline, theme, o.deadline < today))
        for p in self.projects.projects_due_between(today - timedelta(days=3650), end, only_open=True):
            out.append(Deadline("projeto", p.name, p.due_date, "", p.due_date < today))
        for r in self.projects.requirements_due_between(today - timedelta(days=3650), end, only_open=True):
            proj = self.projects.get_project(r.project_id)
            out.append(Deadline("requisito", r.title, r.due_date, proj.name if proj else "", r.due_date < today))
        out.sort(key=lambda d: d.due)
        return out

    # ------------------------------------------------------------------ fatos
    def _facts(self, data: DashboardData) -> msgs.MessageFacts:
        flags: set[str] = set()
        v: dict[str, str] = {}
        today = data.today
        yesterday = today - timedelta(days=1)
        y_target = self.goals.target_seconds_for(yesterday)
        y_studied = self.study.total_seconds(yesterday, yesterday)
        if y_target is not None and y_studied < y_target:
            flags.add("daily_missed_yesterday")
            v.update(yesterday_goal=fmt_hm(y_target), yesterday_studied=fmt_hm(y_studied),
                     yesterday_missing=fmt_hm(y_target - y_studied))
        if data.today_target is not None:
            v.update(today_goal=fmt_hm(data.today_target), today_studied=fmt_hm(data.studied_today),
                     today_missing=fmt_hm(max(0, data.today_target - data.studied_today)))
            flags.add("daily_met" if data.studied_today >= data.today_target else "daily_pending_today")
        m = data.monthly
        if m is not None:
            v.update(month_percent=fmt_percent(m.percent), month_remaining=fmt_hm(m.remaining_seconds),
                     month_studied=fmt_hm(m.studied_seconds), month_goal=fmt_hm(m.target_seconds),
                     days_left=str(m.days_left),
                     required_daily=fmt_hm(m.required_daily_seconds or 0))
            first, _ = month_bounds(today.year, today.month)
            elapsed = max(1, (today - first).days + 1)
            v["avg_daily"] = fmt_hm(m.studied_seconds / elapsed)
            if m.completed:
                flags.add("month_done")
            else:
                if data.monthly_at_risk:
                    flags.add("month_risk")
                else:
                    flags.add("month_ok")
                if m.days_left <= 5 and m.remaining_seconds > 0:
                    flags.add("little_time_left")
                if elapsed >= 4 and m.required_daily_seconds and m.studied_seconds / elapsed < 0.7 * m.required_daily_seconds:
                    flags.add("slow_pace")
        pend = [o for o, _ in data.pending_objectives if o.closed_at is None and o.deadline >= today]
        if pend:
            flags.add("objectives_pending")
            v.update(pending_objectives=str(len(pend)),
                     next_objective=f"“{pend[0].title}” em {pend[0].deadline.strftime('%d/%m')}")
        if data.overdue_objectives:
            flags.add("objectives_overdue")
            v["overdue_objectives"] = str(data.overdue_objectives)
        if not flags and data.monthly is None and data.today_target is None:
            flags.add("no_goals")
        return msgs.MessageFacts(flags, v)

    def messages(self, data: DashboardData, remember: bool = True) -> list[msgs.DashboardMessage]:
        if not self.settings.get("show_messages"):
            return []
        recent = list(self.settings.get("recent_messages"))
        picked = msgs.pick_messages(self._facts(data), recent, limit=2, rng=self.rng)
        if remember and picked:
            recent.extend(m.key for m in picked)
            self.settings.set("recent_messages", recent[-24:], publish=False)
        return picked

    # ------------------------------------------------------------------ geral
    def load(self, with_messages: bool = True) -> DashboardData:
        today = self.clock.today()
        first, last = month_bounds(today.year, today.month)
        studied_today = self.study.total_seconds(today, today)
        studied_month = self.study.total_seconds(first, last)
        goal = self.goals.repo.get_monthly_for(today.year, today.month)
        monthly = self.goals.monthly_progress(today.year, today.month)
        target = self.goals.target_seconds_for(today)
        records = self.goals.day_records(today - timedelta(days=13), today)
        from ..domain.goals import daily_status
        last_days = [(r.date, r.studied_seconds, r.target_seconds,
                      daily_status(r.date, today, r.target_seconds, r.studied_seconds)) for r in records]
        month_records = self.goals.day_records(first, today)
        met = sum(1 for r in month_records if r.has_target and r.met)
        missed = sum(1 for r in month_records if r.has_target and not r.met and r.date < today)
        pending = self.plans.pending_objectives()
        overdue = sum(1 for o, _ in pending if o.closed_at is not None or o.deadline < today)
        data = DashboardData(
            today=today, studied_today=studied_today, studied_month=studied_month,
            monthly_goal_minutes=goal.target_minutes if goal else None, monthly=monthly,
            monthly_at_risk=self.goals.monthly_at_risk(today.year, today.month),
            today_target=target, today_status=self.goals.day_status(today), last_days=last_days,
            daily_met=met, daily_missed=missed, pending_objectives=pending, overdue_objectives=overdue,
            running_projects=[(p, self.project_service.project_progress(p.id))
                              for p in self.projects.list_projects(ProjectStatus.EM_ANDAMENTO)],
            deadlines=self.upcoming_deadlines(),
            evaluation=self.evaluation.preview(today.year, today.month))
        if with_messages:
            data.messages = self.messages(data)
        return data
