"""Avaliação mensal (prévia e fechamento imutável) e índice anual."""
from __future__ import annotations

from datetime import date
from typing import Optional

from ..domain import evaluation as ev
from ..domain.clock import Clock
from ..domain.dates import date_range, month_bounds, add_months
from ..domain.errors import BusinessRuleError, EvaluationNotAvailableError, ValidationError
from ..domain.models import MonthlyEvaluationRecord
from ..infrastructure.database import Database
from ..persistence.evaluation_repo import EvaluationRepository
from ..persistence.goal_repo import GoalRepository
from ..persistence.plan_repo import PlanRepository
from ..persistence.study_repo import StudyRepository
from .events import EventBus, Topics
from .goal_service import GoalService
from .settings_service import SettingsService


class EvaluationService:
    def __init__(self, db: Database, repo: EvaluationRepository, goals: GoalService, goal_repo: GoalRepository,
                 study: StudyRepository, plans: PlanRepository, settings: SettingsService,
                 clock: Clock, events: EventBus, formula=ev.DEFAULT_FORMULA):
        self.db, self.repo, self.goals, self.goal_repo = db, repo, goals, goal_repo
        self.study, self.plans, self.settings = study, plans, settings
        self.clock, self.events, self.formula = clock, events, formula

    # ------------------------------------------------------------------ entrada
    def tracking_start(self) -> Optional[date]:
        """Primeiro dia de uso do sistema: primeiro estudo ou primeira meta/planejamento criados."""
        dates: list[date] = []
        first = self.study.first_study_date()
        if first:
            dates.append(first)
        dates += [g.created_at.date() for g in self.goal_repo.list_daily()]
        dates += [g.created_at.date() for g in self.goal_repo.list_monthly()]
        dates += [p.start_date for p in self.plans.list_plans()]
        return min(dates) if dates else None

    def build_input(self, year: int, month: int) -> ev.MonthInput:
        first, last = month_bounds(year, month)
        today = self.clock.today()
        is_final = today > last
        if is_final:
            until = last
        elif today < first:
            until = first          # mês futuro: sem dias avaliáveis
        else:
            until = today          # mês corrente: prévia até hoje
        if today < first:
            days = []
        else:
            records = self.goals.day_records(first, until)
            # No mês corrente, hoje ainda está em curso: só entra se a meta já foi cumprida.
            days = records if is_final else [d for d in records if d.date < today or d.met]
        mg = self.goal_repo.get_monthly_for(year, month)
        studied_month = self.study.total_seconds(first, min(until, last)) if today >= first else 0
        objs = []
        for o, _theme in self.plans.objectives_due_between(first, last):
            objs.append(ev.ObjectiveRecord(o.id, o.title, o.weight, o.deadline, o.completed,
                                           o.completed_at.date() if o.completed_at else None, o.completed_late))
        return ev.MonthInput(year, month, until, is_final, days,
                             mg.target_seconds if mg else None, studied_month, objs,
                             self.tracking_start())

    # ------------------------------------------------------------------- prévia
    def preview(self, year: int, month: int) -> ev.EvaluationResult:
        return self.formula.evaluate(self.build_input(year, month), self.settings.eval_weights())

    def get_closed(self, year: int, month: int) -> Optional[MonthlyEvaluationRecord]:
        return self.repo.get(year, month)

    # --------------------------------------------------------------- fechamento
    def close_month(self, year: int, month: int) -> MonthlyEvaluationRecord:
        today = self.clock.today()
        _, last = month_bounds(year, month)
        if self.repo.get(year, month):
            raise BusinessRuleError("Este mês já foi encerrado e não pode ser reaberto.")
        if today <= last:
            raise BusinessRuleError("Só é possível encerrar a avaliação depois que o mês terminar.")
        inp = self.build_input(year, month)
        result = self.formula.evaluate(inp, self.settings.eval_weights())
        if not result.evaluable:
            raise EvaluationNotAvailableError("Não há metas nem objetivos nesse mês para avaliar.")
        data = {"input": inp.to_dict(), "weights": dict(result.weights),
                "formula_version": result.formula_version,
                "bands": [[f, l] for f, l in ev.CLASSIFICATION_BANDS]}
        self.repo.insert(year, month, result.score, result.classification, result.monthly_goal_completed,
                         result.formula_version, [c.to_dict() for c in result.criteria], data, self.clock.now())
        self.events.publish(Topics.EVALUATION)
        return self.repo.get(year, month)

    def close_due_months(self) -> list[MonthlyEvaluationRecord]:
        """Encerra automaticamente os meses passados avaliáveis ainda abertos."""
        today = self.clock.today()
        candidates: list[date] = []
        d = self.study.first_study_date()
        if d:
            candidates.append(d)
        for g in self.goal_repo.list_monthly():
            candidates.append(date(g.year, g.month, 1))
        for g in self.goal_repo.list_daily():
            candidates.append((g.start_date or g.goal_date or today))
        for o in self.plans.all_objectives():
            candidates.append(o.deadline)
        if not candidates:
            return []
        y, m = min(candidates).year, min(candidates).month
        closed = []
        while (y, m) < (today.year, today.month):
            if not self.repo.get(y, m):
                try:
                    closed.append(self.close_month(y, m))
                except EvaluationNotAvailableError:
                    pass
            y, m = add_months(y, m, 1)
        return closed

    # -------------------------------------------------------------- índice anual
    def annual_index(self, year: int) -> ev.AnnualIndex:
        return ev.annual_index({r.month: r.score for r in self.repo.list_year(year)})

    def closed_for_year(self, year: int) -> list[MonthlyEvaluationRecord]:
        return self.repo.list_year(year)

    def years_available(self) -> list[int]:
        years = set(self.repo.years())
        years.add(self.clock.today().year)
        return sorted(years)
