"""Avaliação mensal (0–100) — política de avaliação, pura e substituível.

FÓRMULA (versão ``v1-media-ponderada``)
---------------------------------------
Nota = 100 × Σ(peso_i × resultado_i) / Σ(peso_i), somando apenas os critérios
*aplicáveis* naquele mês e com peso > 0. Cada resultado_i está em [0, 1], logo a
nota fica sempre entre 0 e 100.

Critérios (cada falha é penalizada em UM único critério):

* daily_goals  — dias com meta que foram cumpridos / dias com meta já encerrados.
                 Binário por dia: sem compensação entre dias.
* monthly_goal — min(1, estudado / meta mensal).
* objectives   — Σ pesos dos objetivos concluídos (em qualquer data) / Σ pesos de
                 todos os objetivos com prazo no mês. Objetivo não concluído
                 penaliza aqui (e só aqui).
* punctuality  — Σ pesos dos concluídos NO PRAZO / Σ pesos dos concluídos.
                 Só mede atraso; objetivo não concluído não entra (já foi
                 penalizado em "objectives"). Cobre "pontualidade" e
                 "cumprimento dos prazos".
* regularity   — 1 − dias_de_abandono / dias_considerados. "Abandono" são os dias
                 além de 2 dias seguidos sem estudar. Dias com meta não cumprida
                 saem do cálculo (numerador e denominador): já foram penalizados em
                 daily_goals. Dias anteriores ao primeiro uso do sistema também não
                 contam. Se não sobrar nenhum dia, o critério não se aplica.

Os pesos dos critérios são configuráveis; critérios sem dados no mês ficam fora
e os pesos restantes são renormalizados. Sem nenhum critério aplicável o mês não
é avaliável (nota ``None``) — nunca vira zero.

Classificação: ≥90 Excelente · ≥75 Bom · ≥50 Atenção · <50 Ruim.
"Meta concluída" é um selo adicional: meta mensal de tempo atingida.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Mapping, Optional, Sequence

FORMULA_VERSION = "v1-media-ponderada"

CRITERIA_ORDER = ["daily_goals", "monthly_goal", "objectives", "punctuality", "regularity"]
CRITERIA_LABELS = {
    "daily_goals": "Metas diárias",
    "monthly_goal": "Meta mensal",
    "objectives": "Objetivos semanais",
    "punctuality": "Pontualidade e prazos",
    "regularity": "Regularidade",
}
DEFAULT_WEIGHTS = {"daily_goals": 30.0, "monthly_goal": 20.0, "objectives": 25.0,
                   "punctuality": 10.0, "regularity": 15.0}

GAP_TOLERANCE_DAYS = 2
CLASSIFICATION_BANDS = [(90.0, "Excelente"), (75.0, "Bom"), (50.0, "Atenção"), (0.0, "Ruim")]
GOAL_REACHED_LABEL = "Meta concluída"


def classify(score: Optional[float]) -> Optional[str]:
    if score is None:
        return None
    for floor, label in CLASSIFICATION_BANDS:
        if score >= floor:
            return label
    return CLASSIFICATION_BANDS[-1][1]


def normalize_weights(weights: Optional[Mapping[str, Any]]) -> dict[str, float]:
    result = dict(DEFAULT_WEIGHTS)
    if weights:
        for key in CRITERIA_ORDER:
            if key in weights:
                try:
                    value = float(weights[key])
                except (TypeError, ValueError):
                    continue
                result[key] = max(0.0, value)
    return result


# ---------------------------------------------------------------- entradas
@dataclass(frozen=True)
class DayRecord:
    date: date
    target_seconds: Optional[int]
    studied_seconds: int

    @property
    def has_target(self) -> bool:
        return self.target_seconds is not None

    @property
    def met(self) -> bool:
        return self.target_seconds is not None and self.studied_seconds >= self.target_seconds


@dataclass(frozen=True)
class ObjectiveRecord:
    id: int
    title: str
    weight: float
    deadline: date
    completed: bool
    completed_on: Optional[date]
    late: bool


@dataclass(frozen=True)
class MonthInput:
    year: int
    month: int
    evaluated_until: date
    is_final: bool
    days: Sequence[DayRecord]
    monthly_goal_seconds: Optional[int]
    monthly_studied_seconds: int
    objectives: Sequence[ObjectiveRecord]
    tracking_start: Optional[date] = None      # primeiro dia de uso do sistema

    def to_dict(self) -> dict:
        return {
            "year": self.year, "month": self.month,
            "tracking_start": self.tracking_start.isoformat() if self.tracking_start else None,
            "evaluated_until": self.evaluated_until.isoformat(),
            "is_final": self.is_final,
            "monthly_goal_seconds": self.monthly_goal_seconds,
            "monthly_studied_seconds": self.monthly_studied_seconds,
            "days": [{"date": d.date.isoformat(), "target_seconds": d.target_seconds,
                      "studied_seconds": d.studied_seconds} for d in self.days],
            "objectives": [{"id": o.id, "title": o.title, "weight": o.weight,
                            "deadline": o.deadline.isoformat(), "completed": o.completed,
                            "completed_on": o.completed_on.isoformat() if o.completed_on else None,
                            "late": o.late} for o in self.objectives],
        }


# ---------------------------------------------------------------- resultados
@dataclass(frozen=True)
class CriterionResult:
    key: str
    label: str
    applicable: bool
    score: Optional[float]          # 0..1
    summary: str
    weight: float = 0.0
    detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "applicable": self.applicable,
                "score": self.score, "summary": self.summary, "weight": self.weight,
                "detail": self.detail}


@dataclass(frozen=True)
class EvaluationResult:
    score: Optional[float]
    classification: Optional[str]
    monthly_goal_completed: bool
    criteria: Sequence[CriterionResult]
    weights: Mapping[str, float]
    is_final: bool
    formula_version: str = FORMULA_VERSION

    @property
    def evaluable(self) -> bool:
        return self.score is not None

    @property
    def display_label(self) -> str:
        if self.classification is None:
            return "Sem dados"
        if self.monthly_goal_completed:
            return f"{self.classification} · {GOAL_REACHED_LABEL}"
        return self.classification


# ---------------------------------------------------------------- critérios
def _na(key: str, why: str) -> CriterionResult:
    return CriterionResult(key, CRITERIA_LABELS[key], False, None, why)


def calc_daily_goals(inp: MonthInput) -> CriterionResult:
    with_goal = [d for d in inp.days if d.has_target]
    if not with_goal:
        return _na("daily_goals", "Nenhum dia com meta no período.")
    met = [d for d in with_goal if d.met]
    missed = [d for d in with_goal if not d.met]
    score = len(met) / len(with_goal)
    return CriterionResult(
        "daily_goals", CRITERIA_LABELS["daily_goals"], True, score,
        f"{len(met)} de {len(with_goal)} metas diárias cumpridas",
        detail={"total": len(with_goal), "met": len(met), "missed": len(missed),
                "met_dates": [d.date.isoformat() for d in met],
                "missed_dates": [d.date.isoformat() for d in missed]})


def calc_monthly_goal(inp: MonthInput) -> CriterionResult:
    if not inp.monthly_goal_seconds:
        return _na("monthly_goal", "Sem meta mensal cadastrada.")
    score = min(1.0, inp.monthly_studied_seconds / inp.monthly_goal_seconds)
    return CriterionResult(
        "monthly_goal", CRITERIA_LABELS["monthly_goal"], True, score,
        f"{score * 100:.0f}% da meta mensal atingida",
        detail={"goal_seconds": inp.monthly_goal_seconds, "studied_seconds": inp.monthly_studied_seconds})


def calc_objectives(inp: MonthInput) -> CriterionResult:
    objs = list(inp.objectives)
    total_w = sum(o.weight for o in objs)
    if not objs or total_w <= 0:
        return _na("objectives", "Nenhum objetivo com prazo no período.")
    done = [o for o in objs if o.completed]
    pend = [o for o in objs if not o.completed]
    score = sum(o.weight for o in done) / total_w
    return CriterionResult(
        "objectives", CRITERIA_LABELS["objectives"], True, score,
        f"{len(done)} de {len(objs)} objetivos concluídos (peso {score * 100:.0f}%)",
        detail={"completed": [o.title for o in done], "pending": [o.title for o in pend],
                "total_weight": total_w})


def calc_punctuality(inp: MonthInput) -> CriterionResult:
    done = [o for o in inp.objectives if o.completed]
    done_w = sum(o.weight for o in done)
    if not done or done_w <= 0:
        return _na("punctuality", "Nenhum objetivo concluído para medir pontualidade.")
    on_time_w = sum(o.weight for o in done if not o.late)
    score = on_time_w / done_w
    late = [o.title for o in done if o.late]
    return CriterionResult(
        "punctuality", CRITERIA_LABELS["punctuality"], True, score,
        f"{len(done) - len(late)} de {len(done)} concluídos no prazo",
        detail={"late": late})


def calc_regularity(inp: MonthInput) -> CriterionResult:
    """Dias com meta NÃO cumprida já são punidos em "daily_goals": saem da regularidade
    (numerador e denominador) para não penalizar a mesma falha duas vezes. Dias anteriores
    ao primeiro uso do sistema também não contam."""
    days = [d for d in inp.days if inp.tracking_start is None or d.date >= inp.tracking_start]
    if not days:
        return _na("regularity", "Período sem dias avaliáveis.")
    penalized: list[date] = []
    run: list[DayRecord] = []

    def flush() -> None:
        if len(run) > GAP_TOLERANCE_DAYS:
            penalized.extend(d.date for d in run[GAP_TOLERANCE_DAYS:])

    for d in days:
        if d.studied_seconds == 0:
            run.append(d)
        else:
            flush()
            run = []
    flush()
    already = {d.date for d in days if d.has_target and not d.met}
    considered = [d for d in days if d.date not in already]
    if not considered:
        return _na("regularity", "Todos os dias já foram avaliados pelas metas diárias.")
    penalized = [d for d in penalized if d not in already]
    score = 1.0 - len(penalized) / len(considered)
    return CriterionResult(
        "regularity", CRITERIA_LABELS["regularity"], True, score,
        f"{len(penalized)} dia(s) de abandono em {len(considered)}",
        detail={"penalized_dates": [d.isoformat() for d in penalized]})


# ---------------------------------------------------------------- fórmula
class WeightedCriteriaFormula:
    """Fórmula padrão. Trocar a política = fornecer outro objeto com ``evaluate``."""

    version = FORMULA_VERSION

    def evaluate(self, inp: MonthInput, weights: Optional[Mapping[str, Any]] = None) -> EvaluationResult:
        w = normalize_weights(weights)
        raw = [calc_daily_goals(inp), calc_monthly_goal(inp), calc_objectives(inp),
               calc_punctuality(inp), calc_regularity(inp)]
        has_basis = any(c.applicable for c in raw if c.key != "regularity")
        criteria: list[CriterionResult] = []
        for c in raw:
            if c.key == "regularity" and not has_basis:
                c = _na("regularity", "Sem metas ou objetivos no período.")
            criteria.append(replace(c, weight=w[c.key]))
        used = [c for c in criteria if c.applicable and c.weight > 0 and c.score is not None]
        goal_reached = bool(inp.monthly_goal_seconds) and inp.monthly_studied_seconds >= inp.monthly_goal_seconds
        if not used:
            return EvaluationResult(None, None, goal_reached, criteria, w, inp.is_final, self.version)
        total_w = sum(c.weight for c in used)
        score = 100.0 * sum(c.weight * c.score for c in used) / total_w
        score = round(max(0.0, min(100.0, score)), 2)
        return EvaluationResult(score, classify(score), goal_reached, criteria, w, inp.is_final, self.version)


DEFAULT_FORMULA = WeightedCriteriaFormula()


def evaluate(inp: MonthInput, weights: Optional[Mapping[str, Any]] = None,
             formula: WeightedCriteriaFormula = DEFAULT_FORMULA) -> EvaluationResult:
    return formula.evaluate(inp, weights)


# ---------------------------------------------------------------- índice anual
@dataclass(frozen=True)
class AnnualIndex:
    average: Optional[float]
    months: dict          # mês -> nota (apenas encerrados)
    best: Optional[tuple]    # (mês, nota)
    worst: Optional[tuple]


def annual_index(scores_by_month: Mapping[int, float]) -> AnnualIndex:
    """Média simples dos meses encerrados. Meses futuros/sem avaliação NÃO viram zero."""
    if not scores_by_month:
        return AnnualIndex(None, {}, None, None)
    avg = sum(scores_by_month.values()) / len(scores_by_month)
    best = max(scores_by_month.items(), key=lambda kv: (kv[1], -kv[0]))
    worst = min(scores_by_month.items(), key=lambda kv: (kv[1], kv[0]))
    return AnnualIndex(round(avg, 2), dict(sorted(scores_by_month.items())), best, worst)
