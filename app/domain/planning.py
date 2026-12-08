"""Regras do planejamento semanal e dos objetivos (puro)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional, Sequence

from .errors import (MandatoryObjectiveActiveError, ValidationError, WeightsSumError,
                     BusinessRuleError)
from .models import Objective, ObjectiveOutcome, PlanMode

WEIGHT_TOLERANCE = 0.01   # pontos percentuais


def validate_weight(weight: float) -> float:
    try:
        weight = round(float(weight), 2)
    except (TypeError, ValueError):
        raise ValidationError("Peso inválido.")
    if weight <= 0 or weight > 100:
        raise ValidationError("O peso deve estar entre 0,01% e 100%.")
    return weight


def weights_sum(objectives: Iterable[Objective]) -> float:
    return round(sum(o.weight for o in objectives), 2)


def validate_weights_sum(objectives: Sequence[Objective]) -> None:
    """Os pesos devem somar exatamente 100% para finalizar o planejamento."""
    if not objectives:
        raise WeightsSumError("O planejamento precisa ter ao menos um objetivo.")
    total = weights_sum(objectives)
    if abs(total - 100.0) > WEIGHT_TOLERANCE:
        raise WeightsSumError(f"Os pesos dos objetivos somam {total:.2f}% — devem somar 100%.")


def is_closed(obj: Objective, today: date) -> bool:
    """Objetivo encerrado: já marcado como encerrado OU com prazo vencido."""
    return obj.closed_at is not None or obj.deadline < today


def outcome(obj: Objective, today: date) -> ObjectiveOutcome:
    if obj.completed:
        return ObjectiveOutcome.CONCLUIDO_ATRASADO if obj.completed_late else ObjectiveOutcome.CONCLUIDO_NO_PRAZO
    if is_closed(obj, today):
        return ObjectiveOutcome.NAO_REALIZADO
    return ObjectiveOutcome.PENDENTE


def is_active_mandatory(obj: Objective, today: date) -> bool:
    """Obrigatório 'ativo' = pendente e ainda não encerrado nem vencido."""
    return obj.is_mandatory and not obj.completed and not is_closed(obj, today)


def check_can_create_objective(mode: PlanMode, existing: Sequence[Objective],
                               is_mandatory: bool, today: date) -> None:
    """Modo flexível: sempre livre. Modo obrigatório: bloqueia criação enquanto
    houver obrigatório ativo (o que também impede um segundo obrigatório)."""
    if mode == PlanMode.FLEXIVEL:
        if is_mandatory:
            raise BusinessRuleError("Objetivo obrigatório só existe no modo obrigatório.")
        return
    active = [o for o in existing if is_active_mandatory(o, today)]
    if active:
        if is_mandatory:
            raise MandatoryObjectiveActiveError(
                f"Já existe um objetivo obrigatório ativo (“{active[0].title}”). "
                "Só pode haver um por vez.")
        raise MandatoryObjectiveActiveError(
            f"Há um objetivo obrigatório pendente (“{active[0].title}”). "
            "Conclua-o (ou aguarde o vencimento) para criar novos objetivos.")


@dataclass(frozen=True)
class PlanStats:
    total: int
    completed: int
    on_time: int
    late: int               # concluídos com atraso
    not_done: int           # encerrados sem conclusão
    pending: int            # ainda dentro do prazo
    completion_percent: float      # ponderado pelos pesos (concluídos / total)
    punctuality_percent: Optional[float]   # ponderado: no prazo entre os concluídos


def plan_stats(objectives: Sequence[Objective], today: date) -> PlanStats:
    total_w = sum(o.weight for o in objectives)
    done_w = sum(o.weight for o in objectives if o.completed)
    on_time_w = sum(o.weight for o in objectives if o.completed and not o.completed_late)
    outcomes = [outcome(o, today) for o in objectives]
    completion = (done_w / total_w * 100.0) if total_w else 0.0
    punctuality = (on_time_w / done_w * 100.0) if done_w else None
    return PlanStats(
        total=len(objectives),
        completed=sum(1 for o in objectives if o.completed),
        on_time=outcomes.count(ObjectiveOutcome.CONCLUIDO_NO_PRAZO),
        late=outcomes.count(ObjectiveOutcome.CONCLUIDO_ATRASADO),
        not_done=outcomes.count(ObjectiveOutcome.NAO_REALIZADO),
        pending=outcomes.count(ObjectiveOutcome.PENDENTE),
        completion_percent=completion,
        punctuality_percent=punctuality,
    )
