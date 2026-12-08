"""Entidades do domínio e enumerações."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional


class LabeledEnum(str, Enum):
    @property
    def label(self) -> str:
        return self._labels()[self.value]

    @classmethod
    def _labels(cls) -> dict:  # pragma: no cover - sobrescrito
        return {}


class ProjectStatus(LabeledEnum):
    NAO_INICIADO = "nao_iniciado"
    EM_ANDAMENTO = "em_andamento"
    PAUSADO = "pausado"
    CONCLUIDO = "concluido"
    CANCELADO = "cancelado"

    @classmethod
    def _labels(cls):
        return {"nao_iniciado": "Não iniciado", "em_andamento": "Em andamento",
                "pausado": "Pausado", "concluido": "Concluído", "cancelado": "Cancelado"}


class RequirementStatus(LabeledEnum):
    PENDENTE = "pendente"
    EM_ANDAMENTO = "em_andamento"
    CONCLUIDO = "concluido"

    @classmethod
    def _labels(cls):
        return {"pendente": "Pendente", "em_andamento": "Em andamento", "concluido": "Concluído"}


class GoalKind(LabeledEnum):
    RECORRENTE = "recorrente"
    EXCEPCIONAL = "excepcional"

    @classmethod
    def _labels(cls):
        return {"recorrente": "Recorrente", "excepcional": "Excepcional"}


class GoalStatus(LabeledEnum):
    ATIVA = "ativa"
    CONCLUIDA = "concluida"

    @classmethod
    def _labels(cls):
        return {"ativa": "Ativa", "concluida": "Concluída"}


class DayGoalStatus(LabeledEnum):
    SEM_META = "sem_meta"
    CUMPRIDA = "cumprida"
    NAO_CUMPRIDA = "nao_cumprida"
    EM_ANDAMENTO = "em_andamento"   # hoje, ainda abaixo da meta
    FUTURA = "futura"

    @classmethod
    def _labels(cls):
        return {"sem_meta": "Sem meta", "cumprida": "Cumprida", "nao_cumprida": "Não cumprida",
                "em_andamento": "Em andamento", "futura": "Futura"}


class PlanMode(LabeledEnum):
    FLEXIVEL = "flexivel"
    OBRIGATORIO = "obrigatorio"

    @classmethod
    def _labels(cls):
        return {"flexivel": "Flexível", "obrigatorio": "Obrigatório"}


class PlanStatus(LabeledEnum):
    ATIVO = "ativo"
    FINALIZADO = "finalizado"

    @classmethod
    def _labels(cls):
        return {"ativo": "Ativo", "finalizado": "Finalizado"}


class ObjectiveStatus(LabeledEnum):
    PENDENTE = "pendente"
    CONCLUIDO = "concluido"

    @classmethod
    def _labels(cls):
        return {"pendente": "Pendente", "concluido": "Concluído"}


class ObjectiveOutcome(LabeledEnum):
    CONCLUIDO_NO_PRAZO = "no_prazo"
    CONCLUIDO_ATRASADO = "atrasado"
    NAO_REALIZADO = "nao_realizado"
    PENDENTE = "pendente"

    @classmethod
    def _labels(cls):
        return {"no_prazo": "Concluído no prazo", "atrasado": "Concluído com atraso",
                "nao_realizado": "Não realizado", "pendente": "Pendente"}


class SessionState(LabeledEnum):
    RUNNING = "running"
    PAUSED = "paused"
    FINISHING = "finishing"

    @classmethod
    def _labels(cls):
        return {"running": "Em andamento", "paused": "Pausada", "finishing": "Encerrando"}


class PeriodKind(LabeledEnum):
    BIMESTRE = "bimestre"
    TRIMESTRE = "trimestre"
    SEMESTRE = "semestre"
    MODULO = "modulo"
    OUTRO = "outro"

    @classmethod
    def _labels(cls):
        return {"bimestre": "Bimestre", "trimestre": "Trimestre", "semestre": "Semestre",
                "modulo": "Módulo", "outro": "Outro"}


# ------------------------------------------------------------------ entidades
@dataclass
class Category:
    id: int
    name: str
    color: Optional[str] = None
    is_default: bool = False


@dataclass
class StudyEntry:
    id: int
    title: str
    description: str
    content: str
    category_id: int
    category_name: str
    project_id: Optional[int]
    project_name: Optional[str]
    discipline_id: Optional[int]
    discipline_name: Optional[str]
    started_at: datetime
    ended_at: datetime
    study_date: date
    duration_seconds: int


@dataclass
class ActiveSession:
    state: SessionState
    started_at: datetime
    accumulated_seconds: float
    running_since: Optional[datetime]
    heartbeat_at: datetime


@dataclass
class Project:
    id: int
    name: str
    description: str
    start_date: date
    due_date: Optional[date]
    status: ProjectStatus


@dataclass
class Folder:
    id: int
    project_id: int
    parent_id: Optional[int]
    name: str


@dataclass
class Requirement:
    id: int
    project_id: int
    folder_id: Optional[int]
    title: str
    description: str
    status: RequirementStatus
    due_date: Optional[date]
    category_id: Optional[int]
    category_name: Optional[str]
    completed_at: Optional[datetime]


@dataclass
class RequirementComment:
    id: int
    requirement_id: int
    body: str
    created_at: datetime


@dataclass
class DailyGoal:
    id: int
    kind: GoalKind
    weekday: Optional[int]
    goal_date: Optional[date]
    start_date: Optional[date]
    end_date: Optional[date]
    target_minutes: int
    status: GoalStatus
    created_at: datetime
    completed_at: Optional[datetime]

    @property
    def target_seconds(self) -> int:
        return self.target_minutes * 60


@dataclass
class MonthlyGoal:
    id: int
    year: int
    month: int
    target_minutes: int
    status: GoalStatus
    created_at: datetime
    completed_at: Optional[datetime]

    @property
    def target_seconds(self) -> int:
        return self.target_minutes * 60


@dataclass
class WeeklyPlan:
    id: int
    theme: str
    description: str
    start_date: date
    end_date: date
    mode: PlanMode
    status: PlanStatus
    finalized_at: Optional[datetime]


@dataclass
class Objective:
    id: int
    plan_id: int
    title: str
    description: str
    weight: float
    deadline: date
    status: ObjectiveStatus
    is_mandatory: bool
    completed_at: Optional[datetime]
    completed_late: bool
    closed_at: Optional[datetime]

    @property
    def completed(self) -> bool:
        return self.status == ObjectiveStatus.CONCLUIDO


@dataclass
class MonthlyEvaluationRecord:
    id: int
    year: int
    month: int
    score: float
    classification: str
    monthly_goal_completed: bool
    formula_version: str
    criteria: list
    data: dict
    closed_at: datetime


@dataclass
class Course:
    id: int
    name: str
    institution: str
    description: str
    period: str


@dataclass
class Teacher:
    id: int
    name: str
    email: str
    notes: str


@dataclass
class Discipline:
    id: int
    course_id: Optional[int]
    course_name: Optional[str]
    name: str
    description: str
    workload_hours: Optional[float]
    teacher_id: Optional[int]
    teacher_name: Optional[str]


@dataclass
class ClassSchedule:
    id: int
    discipline_id: int
    weekday: int
    start_time: str
    end_time: str
    room: str


@dataclass
class GradingPeriod:
    id: int
    name: str
    kind: PeriodKind


@dataclass
class Grade:
    id: int
    value: float
    discipline_id: int
    discipline_name: str
    course_id: Optional[int]
    course_name: Optional[str]
    period_id: Optional[int]
    period_name: Optional[str]
    grade_date: date
    notes: str


@dataclass
class AppNotification:
    id: int
    kind: str
    ref_date: date
    message: str
    created_at: datetime
    read: bool


@dataclass
class ProgressInfo:
    done: int
    total: int

    @property
    def percent(self) -> Optional[float]:
        """None = projeto sem progresso definido (nenhum requisito)."""
        if self.total == 0:
            return None
        return self.done / self.total * 100.0


@dataclass
class FolderNode:
    folder: Folder
    children: list = field(default_factory=list)
    requirements: list = field(default_factory=list)
    progress: ProgressInfo = field(default_factory=lambda: ProgressInfo(0, 0))
