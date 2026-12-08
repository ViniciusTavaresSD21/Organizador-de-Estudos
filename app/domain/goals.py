"""Política de metas diárias e mensais (puro)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional

from .dates import days_in_month, month_bounds
from .errors import ValidationError
from .models import DailyGoal, DayGoalStatus, GoalKind


def applicable_goal(day: date, goals: Iterable[DailyGoal]) -> Optional[DailyGoal]:
    """Meta que vale para `day`. Exceção por data sobrepõe a recorrência."""
    recurring: Optional[DailyGoal] = None
    for g in goals:
        if g.kind == GoalKind.EXCEPCIONAL and g.goal_date == day:
            return g
        if (g.kind == GoalKind.RECORRENTE and g.weekday == day.weekday()
                and g.start_date is not None and g.start_date <= day
                and (g.end_date is None or day <= g.end_date)):
            recurring = g
    return recurring


def daily_status(day: date, today: date, target_seconds: Optional[int],
                 studied_seconds: int) -> DayGoalStatus:
    """Cumprimento diário. NÃO há compensação entre dias."""
    if target_seconds is None:
        return DayGoalStatus.SEM_META
    if studied_seconds >= target_seconds:
        return DayGoalStatus.CUMPRIDA
    if day < today:
        return DayGoalStatus.NAO_CUMPRIDA
    if day == today:
        return DayGoalStatus.EM_ANDAMENTO
    return DayGoalStatus.FUTURA


def validate_minutes(minutes: int) -> int:
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        raise ValidationError("Informe uma duração válida.")
    if minutes <= 0:
        raise ValidationError("A meta deve ser maior que zero.")
    if minutes > 24 * 60:
        raise ValidationError("A meta diária não pode passar de 24 horas.")
    return minutes


@dataclass(frozen=True)
class MonthlyProgress:
    target_seconds: int
    studied_seconds: int
    remaining_seconds: int
    percent: float                      # pode passar de 100
    days_left: int                      # dias restantes, inclui hoje quando o mês é o atual
    required_daily_seconds: Optional[float]   # None => inalcançável (sem dias restantes)

    @property
    def completed(self) -> bool:
        return self.studied_seconds >= self.target_seconds

    @property
    def percent_capped(self) -> float:
        return min(100.0, self.percent)


def monthly_progress(year: int, month: int, target_minutes: int,
                     studied_seconds: int, today: date) -> MonthlyProgress:
    target = target_minutes * 60
    remaining = max(0, target - studied_seconds)
    first, last = month_bounds(year, month)
    if today < first:
        days_left = days_in_month(year, month)
    elif today > last:
        days_left = 0
    else:
        days_left = (last - today).days + 1
    if remaining == 0:
        required: Optional[float] = 0.0
    elif days_left == 0:
        required = None
    else:
        required = remaining / days_left
    pct = (studied_seconds / target * 100.0) if target else 0.0
    return MonthlyProgress(target, studied_seconds, remaining, pct, days_left, required)


def monthly_at_risk(progress: MonthlyProgress, year: int, month: int, today: date) -> bool:
    """Meta mensal em risco: ritmo < 80% do esperado (após 3 dias) ou sem dias restantes."""
    if progress.completed:
        return False
    first, last = month_bounds(year, month)
    if today > last:
        return False   # já terminou: não é "risco", é resultado
    if today < first:
        return False
    elapsed_days = (today - first).days          # dias completos antes de hoje
    if elapsed_days < 3:
        return False
    expected = progress.target_seconds * elapsed_days / days_in_month(year, month)
    return progress.studied_seconds < 0.8 * expected
