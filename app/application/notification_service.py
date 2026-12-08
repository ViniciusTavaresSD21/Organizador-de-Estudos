"""Geração de notificações internas (registradas) que a interface também exibe como avisos do Windows.

Cada notificação é única por (tipo, data): não repete no mesmo dia. Só dispara
quando o horário configurado já passou e a condição ainda é verdadeira.
Funciona enquanto o aplicativo estiver em execução (inclusive minimizado ou na
bandeja). Com o programa totalmente fechado NÃO há notificações — não existe
serviço em segundo plano nesta versão.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Callable, Optional

from ..domain.clock import Clock
from ..domain.dates import fmt_hm
from ..domain import planning as plan_rules
from ..domain.models import AppNotification
from ..persistence.notification_repo import NotificationRepository
from ..persistence.plan_repo import PlanRepository
from ..persistence.project_repo import ProjectRepository
from .dashboard_service import DashboardService
from .events import EventBus, Topics
from .goal_service import GoalService
from .settings_service import SettingsService


def _time_reached(now: datetime, hhmm: str) -> bool:
    h, m = (int(x) for x in hhmm.split(":"))
    return (now.hour, now.minute) >= (h, m)


class NotificationService:
    def __init__(self, repo: NotificationRepository, goals: GoalService, plans: PlanRepository,
                 projects: ProjectRepository, settings: SettingsService, clock: Clock, events: EventBus):
        self.repo, self.goals, self.plans, self.projects = repo, goals, plans, projects
        self.settings, self.clock, self.events = settings, clock, events

    def _emit(self, kind: str, ref: date, message: str, out: list[AppNotification]) -> None:
        nid = self.repo.insert(kind, ref, message, self.clock.now())
        if nid:
            out.append(AppNotification(nid, kind, ref, message, self.clock.now(), False))

    def check(self) -> list[AppNotification]:
        """Retorna somente as notificações NOVAS geradas nesta verificação."""
        if not self.settings.get("notifications_enabled"):
            return []
        now = self.clock.now()
        today = now.date()
        out: list[AppNotification] = []

        # 1) Meta diária ainda não cumprida
        if _time_reached(now, self.settings.get("notify_time_goals")):
            target = self.goals.target_seconds_for(today)
            if target is not None:
                studied = self.goals.study.total_seconds(today, today)
                if studied < target:
                    self._emit("meta_diaria", today,
                               f"Meta de hoje ainda não cumprida: faltam {fmt_hm(target - studied)}.", out)

        # 2) Prazos próximos / vencidos (objetivos, projetos, requisitos)
        if _time_reached(now, self.settings.get("notify_time_deadlines")):
            horizon = today + timedelta(days=int(self.settings.get("deadline_alert_days")))
            for o, theme in self.plans.pending_objectives():
                if o.closed_at is None and today <= o.deadline <= horizon:
                    when = "hoje" if o.deadline == today else f"em {o.deadline.strftime('%d/%m')}"
                    self._emit(f"obj_prazo:{o.id}", today, f"Objetivo “{o.title}” vence {when}.", out)
                elif o.deadline < today:
                    self._emit(f"obj_vencido:{o.id}", o.deadline,
                               f"Objetivo “{o.title}” venceu em {o.deadline.strftime('%d/%m')} sem conclusão.", out)
            for p in self.projects.projects_due_between(today, horizon, only_open=True):
                when = "hoje" if p.due_date == today else f"em {p.due_date.strftime('%d/%m')}"
                self._emit(f"proj_prazo:{p.id}", today, f"Projeto “{p.name}” tem prazo {when}.", out)
            for r in self.projects.requirements_due_between(today, horizon, only_open=True):
                when = "hoje" if r.due_date == today else f"em {r.due_date.strftime('%d/%m')}"
                self._emit(f"req_prazo:{r.id}", today, f"Requisito “{r.title}” tem prazo {when}.", out)

        # 3) Meta mensal em risco
        if _time_reached(now, self.settings.get("notify_time_month")):
            if self.goals.monthly_at_risk(today.year, today.month):
                prog = self.goals.monthly_progress(today.year, today.month)
                self._emit("meta_mensal", today,
                           f"Meta mensal em risco: faltam {fmt_hm(prog.remaining_seconds)} e "
                           f"restam {prog.days_left} dia(s).", out)
        if out:
            self.events.publish(Topics.NOTIFICATIONS)
        return out

    def recent(self, limit: int = 100) -> list[AppNotification]:
        return self.repo.list_recent(limit)

    def unread_count(self) -> int:
        return self.repo.unread_count()

    def mark_all_read(self) -> None:
        self.repo.mark_all_read()
        self.events.publish(Topics.NOTIFICATIONS)
