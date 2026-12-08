"""Cronômetro, registros de estudo, histórico e categorias."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

from ..domain import timer
from ..domain.clock import Clock
from ..domain.dates import period_bounds
from ..domain.errors import (ActiveSessionExistsError, InvalidSessionStateError, NoActiveSessionError,
                             NotFoundError, BusinessRuleError, ValidationError)
from ..domain.models import ActiveSession, Category, SessionState, StudyEntry
from ..infrastructure.database import Database
from ..persistence.academic_repo import AcademicRepository
from ..persistence.project_repo import ProjectRepository
from ..persistence.study_repo import StudyRepository
from .events import EventBus, Topics


@dataclass(frozen=True)
class SessionView:
    state: SessionState
    started_at: datetime
    elapsed_seconds: float


@dataclass(frozen=True)
class StudyForm:
    title: str
    category_id: int
    description: str = ""
    content: str = ""
    project_id: Optional[int] = None
    discipline_id: Optional[int] = None


@dataclass(frozen=True)
class HistoryResult:
    start: Optional[date]
    end: Optional[date]
    entries: list
    total_seconds: int


class StudyService:
    def __init__(self, db: Database, repo: StudyRepository, projects: ProjectRepository,
                 academic: AcademicRepository, clock: Clock, events: EventBus):
        self.db, self.repo, self.projects, self.academic = db, repo, projects, academic
        self.clock, self.events = clock, events

    # ---------------------------------------------------------------- cronômetro
    def _view(self, s: ActiveSession) -> SessionView:
        return SessionView(s.state, s.started_at, timer.elapsed(s, self.clock.now()))

    def _require(self) -> ActiveSession:
        s = self.repo.get_active()
        if s is None:
            raise NoActiveSessionError("Não há sessão de estudo ativa.")
        return s

    def current(self) -> Optional[SessionView]:
        s = self.repo.get_active()
        return self._view(s) if s else None

    def start(self) -> SessionView:
        if self.repo.get_active() is not None:
            raise ActiveSessionExistsError("Já existe uma sessão ativa. Encerre ou cancele a atual.")
        s = timer.new_session(self.clock.now())
        try:
            self.repo.insert_active(s)
        except sqlite3.IntegrityError:        # defesa: id = 1 impede duas sessões
            raise ActiveSessionExistsError("Já existe uma sessão ativa.")
        self.events.publish(Topics.SESSION)
        return self._view(s)

    def pause(self) -> SessionView:
        s = timer.pause(self._require(), self.clock.now())
        self.repo.update_active(s)
        self.events.publish(Topics.SESSION)
        return self._view(s)

    def resume(self) -> SessionView:
        s = timer.resume(self._require(), self.clock.now())
        self.repo.update_active(s)
        self.events.publish(Topics.SESSION)
        return self._view(s)

    def cancel(self) -> None:
        """Descarta a sessão sem salvar nenhum registro."""
        self._require()
        self.repo.delete_active()
        self.events.publish(Topics.SESSION)

    def stop(self) -> SessionView:
        """Encerrar: congela o tempo e aguarda o formulário (salvar/descartar)."""
        s = timer.begin_finish(self._require(), self.clock.now())
        self.repo.update_active(s)
        self.events.publish(Topics.SESSION)
        return self._view(s)

    def reopen_after_form(self) -> SessionView:
        """Formulário fechado sem salvar nem descartar: volta a PAUSADA, sem perder tempo."""
        s = timer.back_to_paused(self._require(), self.clock.now())
        self.repo.update_active(s)
        self.events.publish(Topics.SESSION)
        return self._view(s)

    def discard_finished(self) -> None:
        s = self._require()
        if s.state != SessionState.FINISHING:
            raise InvalidSessionStateError("A sessão não está em fase de encerramento.")
        self.repo.delete_active()
        self.events.publish(Topics.SESSION)

    def save(self, form: StudyForm) -> StudyEntry:
        s = self._require()
        if s.state != SessionState.FINISHING:
            raise InvalidSessionStateError("Encerre a sessão antes de salvar.")
        title = (form.title or "").strip()
        if not title:
            raise ValidationError("Informe o título do estudo.")
        self._check_refs(form.category_id, form.project_id, form.discipline_id)
        seconds = int(s.accumulated_seconds)
        if seconds < 1:
            raise ValidationError("A sessão não acumulou tempo. Descarte-a ou inicie novamente.")
        now = self.clock.now()
        with self.db.transaction():
            eid = self.repo.insert_entry(
                title=title, description=(form.description or "").strip(), content=(form.content or "").strip(),
                category_id=form.category_id, project_id=form.project_id, discipline_id=form.discipline_id,
                started_at=s.started_at, ended_at=now, duration_seconds=seconds, now=now)
            self.repo.delete_active()
        self.events.publish(Topics.SESSION)
        self.events.publish(Topics.STUDY)
        return self.repo.get_entry(eid)

    def heartbeat(self) -> Optional[str]:
        """Chamado periodicamente pela interface. Retorna 'auto_paused' se o PC suspendeu."""
        s = self.repo.get_active()
        if s is None:
            return None
        s2, event = timer.heartbeat(s, self.clock.now())
        self.repo.update_active(s2)
        if event:
            self.events.publish(Topics.SESSION)
        return event

    def on_app_closing(self) -> None:
        """Fechamento do programa: salva o estado, preserva o tempo e pausa."""
        s = self.repo.get_active()
        if s is None:
            return
        self.repo.update_active(timer.back_to_paused(s, self.clock.now()))

    def recover_on_startup(self) -> Optional[SessionView]:
        """Abertura: sessão remanescente (inclusive de encerramento inesperado) vira PAUSADA."""
        s = self.repo.get_active()
        if s is None:
            return None
        s2 = timer.recover_after_unexpected_exit(s, self.clock.now())
        self.repo.update_active(s2)
        self.events.publish(Topics.SESSION)
        return self._view(s2)

    # ----------------------------------------------------------------- validações
    def _check_refs(self, category_id: int, project_id: Optional[int], discipline_id: Optional[int]) -> None:
        if not category_id or self.repo.get_category(category_id) is None:
            raise ValidationError("Selecione uma categoria válida.")
        if project_id and self.projects.get_project(project_id) is None:
            raise ValidationError("Projeto inexistente.")
        if discipline_id and self.academic.get_discipline(discipline_id) is None:
            raise ValidationError("Disciplina inexistente.")

    # -------------------------------------------------------------------- histórico
    def history(self, kind: str, ref: date, *, category_id: Optional[int] = None,
                project_id: Optional[int] = None, discipline_id: Optional[int] = None) -> HistoryResult:
        """kind: dia | semana | mes | ano | tudo"""
        if kind == "tudo":
            start = end = None
        else:
            start, end = period_bounds(kind, ref)
        entries = self.repo.search(start, end, category_id=category_id, project_id=project_id,
                                   discipline_id=discipline_id)
        return HistoryResult(start, end, entries, sum(e.duration_seconds for e in entries))

    def get_entry(self, entry_id: int) -> StudyEntry:
        e = self.repo.get_entry(entry_id)
        if e is None:
            raise NotFoundError("Registro de estudo não encontrado.")
        return e

    def update_entry(self, entry_id: int, form: StudyForm) -> StudyEntry:
        """Edita apenas informações (texto/vínculos). Horário e duração são imutáveis."""
        self.get_entry(entry_id)
        title = (form.title or "").strip()
        if not title:
            raise ValidationError("Informe o título do estudo.")
        self._check_refs(form.category_id, form.project_id, form.discipline_id)
        self.repo.update_entry_info(entry_id, title=title, description=(form.description or "").strip(),
                                    content=(form.content or "").strip(), category_id=form.category_id,
                                    project_id=form.project_id, discipline_id=form.discipline_id,
                                    now=self.clock.now())
        self.events.publish(Topics.STUDY)
        return self.get_entry(entry_id)

    # ------------------------------------------------------------------- categorias
    def list_categories(self) -> list[Category]:
        return self.repo.list_categories()

    def create_category(self, name: str, color: Optional[str] = None) -> Category:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Informe o nome da categoria.")
        try:
            cid = self.repo.add_category(name, color)
        except sqlite3.IntegrityError:
            raise ValidationError("Já existe uma categoria com esse nome.")
        self.events.publish(Topics.STUDY)
        return self.repo.get_category(cid)

    def delete_category(self, category_id: int) -> None:
        cat = self.repo.get_category(category_id)
        if cat is None:
            raise NotFoundError("Categoria não encontrada.")
        if cat.is_default:
            raise BusinessRuleError("Categorias pré-cadastradas não podem ser excluídas.")
        used = self.repo.category_usage(category_id)
        if used:
            raise BusinessRuleError(f"A categoria está em uso por {used} registro(s) de estudo e não pode ser excluída.")
        self.repo.delete_category(category_id)
        self.events.publish(Topics.STUDY)

    def category_stats(self, kind: str, ref: date) -> list[tuple[Optional[int], str, int, int]]:
        if kind == "tudo":
            return self.repo.seconds_grouped("category")
        start, end = period_bounds(kind, ref)
        return self.repo.seconds_grouped("category", start, end)

    # --------------------------------------------------------------------- totais
    def seconds_on(self, day: date) -> int:
        return self.repo.total_seconds(day, day)

    def seconds_between(self, start: date, end: date) -> int:
        return self.repo.total_seconds(start, end)
