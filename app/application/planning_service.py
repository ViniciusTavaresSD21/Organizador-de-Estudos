"""Planejamento semanal, objetivos, modos de cobrança (flexível/obrigatório)."""
from __future__ import annotations

from datetime import date
from typing import Optional

from ..domain import planning as rules
from ..domain.clock import Clock
from ..domain.errors import BusinessRuleError, NotFoundError, ValidationError
from ..domain.models import Objective, PlanMode, PlanStatus, WeeklyPlan
from ..infrastructure.database import Database
from ..persistence.plan_repo import PlanRepository
from .events import EventBus, Topics


class PlanningService:
    def __init__(self, db: Database, repo: PlanRepository, clock: Clock, events: EventBus):
        self.db, self.repo, self.clock, self.events = db, repo, clock, events

    def _changed(self) -> None:
        self.events.publish(Topics.PLANNING)

    # ---------------------------------------------------------------- vencimento
    def expire_overdue(self) -> int:
        """Encerra, no estado em que estão, objetivos pendentes com prazo vencido.
        Nunca reabre nada. Um obrigatório vencido deixa de bloquear a criação."""
        n = self.repo.close_objectives_before(None, self.clock.today(), self.clock.now())
        if n:
            self._changed()
        return n

    # -------------------------------------------------------------- planejamentos
    def get_plan(self, plan_id: int) -> WeeklyPlan:
        p = self.repo.get_plan(plan_id)
        if p is None:
            raise NotFoundError("Planejamento não encontrado.")
        return p

    def active_plan(self) -> Optional[WeeklyPlan]:
        return self.repo.get_active_plan()

    def list_plans(self) -> list[WeeklyPlan]:
        return self.repo.list_plans()

    @staticmethod
    def _check_plan(theme: str, start: Optional[date], end: Optional[date]) -> str:
        theme = (theme or "").strip()
        if not theme:
            raise ValidationError("Informe o tema do planejamento.")
        if start is None or end is None:
            raise ValidationError("Informe as datas inicial e final.")
        if end < start:
            raise ValidationError("A data final não pode ser anterior à inicial.")
        return theme

    def create_plan(self, theme: str, description: str, start_date: date, end_date: date,
                    mode: PlanMode = PlanMode.FLEXIVEL) -> WeeklyPlan:
        theme = self._check_plan(theme, start_date, end_date)
        if self.repo.get_active_plan() is not None:
            raise BusinessRuleError("Já existe um planejamento ativo. Finalize-o antes de criar outro.")
        pid = self.repo.insert_plan(theme, (description or "").strip(), start_date, end_date, mode, self.clock.now())
        self._changed()
        return self.repo.get_plan(pid)

    def update_plan(self, plan_id: int, theme: str, description: str, start_date: date, end_date: date) -> WeeklyPlan:
        plan = self._require_active(plan_id)
        theme = self._check_plan(theme, start_date, end_date)
        for o in self.repo.list_objectives(plan_id):
            if not (start_date <= o.deadline <= end_date):
                raise ValidationError(f"O prazo do objetivo “{o.title}” ficaria fora do novo período.")
        self.repo.update_plan(plan_id, theme, (description or "").strip(), start_date, end_date)
        self._changed()
        return self.repo.get_plan(plan.id)

    def delete_plan(self, plan_id: int) -> None:
        """Somente planejamento SEM objetivos (corrige criação equivocada, evita bloqueio)."""
        self.get_plan(plan_id)
        if self.repo.list_objectives(plan_id):
            raise BusinessRuleError("Só é possível excluir um planejamento que ainda não tem objetivos.")
        self.repo.delete_plan(plan_id)
        self._changed()

    def _require_active(self, plan_id: int) -> WeeklyPlan:
        plan = self.get_plan(plan_id)
        if plan.status != PlanStatus.ATIVO:
            raise BusinessRuleError("O planejamento já foi finalizado e não pode ser alterado.")
        return plan

    # ------------------------------------------------------------------ objetivos
    def objectives(self, plan_id: int) -> list[Objective]:
        return self.repo.list_objectives(plan_id)

    def get_objective(self, oid: int) -> Objective:
        o = self.repo.get_objective(oid)
        if o is None:
            raise NotFoundError("Objetivo não encontrado.")
        return o

    def _check_weight_budget(self, plan_id: int, weight: float, exclude_id: Optional[int] = None) -> None:
        others = sum(o.weight for o in self.repo.list_objectives(plan_id) if o.id != exclude_id)
        if round(others + weight, 2) > 100.0 + rules.WEIGHT_TOLERANCE:
            raise ValidationError(
                f"A soma dos pesos passaria de 100% (já alocado: {others:.2f}%, disponível: {max(0, 100 - others):.2f}%).")

    def create_objective(self, plan_id: int, title: str, description: str = "", weight: float = 0,
                         deadline: Optional[date] = None, mandatory: bool = False) -> Objective:
        self.expire_overdue()
        plan = self._require_active(plan_id)
        title = (title or "").strip()
        if not title:
            raise ValidationError("Informe o título do objetivo.")
        weight = rules.validate_weight(weight)
        deadline = deadline or plan.end_date
        today = self.clock.today()
        if not (plan.start_date <= deadline <= plan.end_date):
            raise ValidationError("O prazo deve estar dentro do período do planejamento.")
        if deadline < today:
            raise ValidationError("O prazo não pode estar no passado.")
        existing = self.repo.list_objectives(plan_id)
        # Regras dos modos de cobrança (bloqueia criação; nunca bloqueia conclusão):
        rules.check_can_create_objective(plan.mode, existing, mandatory, today)
        self._check_weight_budget(plan_id, weight)
        oid = self.repo.insert_objective(plan_id, title, (description or "").strip(), weight, deadline,
                                         mandatory, self.clock.now())
        self._changed()
        return self.repo.get_objective(oid)

    def update_objective(self, oid: int, title: str, description: str, weight: float,
                         deadline: Optional[date] = None) -> Objective:
        obj = self.get_objective(oid)
        plan = self._require_active(obj.plan_id)
        title = (title or "").strip()
        if not title:
            raise ValidationError("Informe o título do objetivo.")
        weight = rules.validate_weight(weight)
        self._check_weight_budget(obj.plan_id, weight, exclude_id=oid)
        new_deadline = obj.deadline
        if deadline is not None and deadline != obj.deadline:
            if obj.completed or rules.is_closed(obj, self.clock.today()):
                raise BusinessRuleError("O prazo de um objetivo concluído ou encerrado não pode mudar.")
            if not (plan.start_date <= deadline <= plan.end_date) or deadline < self.clock.today():
                raise ValidationError("Prazo inválido para este planejamento.")
            new_deadline = deadline
        self.repo.update_objective(oid, title, (description or "").strip(), weight, new_deadline)
        self._changed()
        return self.repo.get_objective(oid)

    def complete_objective(self, oid: int) -> Objective:
        """Conclui (binário). Nunca é bloqueado pelo modo obrigatório. Após o prazo, registra o atraso."""
        obj = self.get_objective(oid)
        self._require_active(obj.plan_id)
        if obj.completed:
            raise BusinessRuleError("O objetivo já está concluído.")
        now = self.clock.now()
        self.repo.complete_objective(oid, now, late=now.date() > obj.deadline)
        self._changed()
        return self.repo.get_objective(oid)

    def delete_objective(self, oid: int) -> None:
        obj = self.get_objective(oid)
        self._require_active(obj.plan_id)
        if obj.completed or rules.is_closed(obj, self.clock.today()):
            raise BusinessRuleError("Objetivos concluídos ou encerrados fazem parte do histórico e não podem ser excluídos.")
        self.repo.delete_objective(oid)
        self._changed()

    # ------------------------------------------------------------------ finalizar
    def finalize_plan(self, plan_id: int) -> WeeklyPlan:
        self.expire_overdue()
        self._require_active(plan_id)
        objectives = self.repo.list_objectives(plan_id)
        rules.validate_weights_sum(objectives)          # pesos == 100%
        with self.db.transaction():
            self.repo.close_pending_of_plan(plan_id, self.clock.now())
            self.repo.finalize_plan(plan_id, self.clock.now())
        self._changed()
        return self.repo.get_plan(plan_id)

    # ------------------------------------------------------------------ consultas
    def weights_total(self, plan_id: int) -> float:
        return rules.weights_sum(self.repo.list_objectives(plan_id))

    def stats(self, plan_id: int) -> rules.PlanStats:
        return rules.plan_stats(self.repo.list_objectives(plan_id), self.clock.today())

    def global_stats(self) -> rules.PlanStats:
        return rules.plan_stats(self.repo.all_objectives(), self.clock.today())

    def mandatory_blocker(self, plan_id: int) -> Optional[Objective]:
        """Objetivo obrigatório que está bloqueando a criação (ou None)."""
        plan = self.get_plan(plan_id)
        if plan.mode != PlanMode.OBRIGATORIO or plan.status != PlanStatus.ATIVO:
            return None
        today = self.clock.today()
        return next((o for o in self.repo.list_objectives(plan_id) if rules.is_active_mandatory(o, today)), None)

    def can_create_objective(self, plan_id: int) -> tuple[bool, str]:
        plan = self.get_plan(plan_id)
        if plan.status != PlanStatus.ATIVO:
            return False, "Planejamento finalizado."
        blocker = self.mandatory_blocker(plan_id)
        if blocker:
            return False, f"Bloqueado pelo objetivo obrigatório “{blocker.title}”."
        return True, ""

    def pending_objectives(self) -> list[tuple[Objective, str]]:
        return self.repo.pending_objectives()
