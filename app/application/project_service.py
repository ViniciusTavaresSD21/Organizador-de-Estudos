"""Projetos de programação, pastas, requisitos, comentários e progresso."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from ..domain.clock import Clock
from ..domain.errors import (BusinessRuleError, FolderNotEmptyError, NotFoundError, ValidationError)
from ..domain.models import (Category, Folder, FolderNode, ProgressInfo, Project, ProjectStatus,
                             Requirement, RequirementComment, RequirementStatus)
from ..infrastructure.database import Database
from ..persistence.project_repo import ProjectRepository
from .events import EventBus, Topics

MOVE_TO_PARENT = "move_to_parent"
DELETE_ALL = "delete_all"


@dataclass
class ProjectTree:
    project: Project
    root_requirements: list = field(default_factory=list)
    folders: list = field(default_factory=list)        # FolderNode de nível 1
    progress: ProgressInfo = field(default_factory=lambda: ProgressInfo(0, 0))


def _progress(reqs: list[Requirement]) -> ProgressInfo:
    return ProgressInfo(sum(1 for r in reqs if r.status == RequirementStatus.CONCLUIDO), len(reqs))


class ProjectService:
    def __init__(self, db: Database, repo: ProjectRepository, clock: Clock, events: EventBus):
        self.db, self.repo, self.clock, self.events = db, repo, clock, events

    def _changed(self) -> None:
        self.events.publish(Topics.PROJECTS)

    # ---------------------------------------------------------------- projetos
    @staticmethod
    def _check_project(name: str, start: Optional[date], due: Optional[date]) -> str:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Informe o nome do projeto.")
        if start is None:
            raise ValidationError("Informe a data de início.")
        if due is not None and due < start:
            raise ValidationError("O prazo final não pode ser anterior à data de início.")
        return name

    def create_project(self, name: str, description: str, start_date: date, due_date: Optional[date] = None,
                       status: ProjectStatus = ProjectStatus.NAO_INICIADO) -> Project:
        name = self._check_project(name, start_date, due_date)
        pid = self.repo.insert_project(name, (description or "").strip(), start_date, due_date, status)
        self._changed()
        return self.repo.get_project(pid)

    def update_project(self, project_id: int, name: str, description: str, start_date: date,
                       due_date: Optional[date], status: ProjectStatus) -> Project:
        self.get_project(project_id)
        name = self._check_project(name, start_date, due_date)
        self.repo.update_project(project_id, name, (description or "").strip(), start_date, due_date, status)
        self._changed()
        return self.repo.get_project(project_id)

    def delete_project(self, project_id: int) -> None:
        """Remove projeto, pastas, requisitos e comentários. Estudos permanecem (sem vínculo).
        A interface exige confirmação antes de chamar."""
        self.get_project(project_id)
        self.repo.delete_project(project_id)
        self._changed()
        self.events.publish(Topics.STUDY)

    def get_project(self, project_id: int) -> Project:
        p = self.repo.get_project(project_id)
        if p is None:
            raise NotFoundError("Projeto não encontrado.")
        return p

    def list_projects(self, status: Optional[ProjectStatus] = None) -> list[Project]:
        return self.repo.list_projects(status)

    def project_progress(self, project_id: int) -> ProgressInfo:
        return _progress(self.repo.list_requirements(project_id))

    def overview(self, status: Optional[ProjectStatus] = None) -> list[tuple[Project, ProgressInfo]]:
        return [(p, self.project_progress(p.id)) for p in self.repo.list_projects(status)]

    # -------------------------------------------------------------------- árvore
    def tree(self, project_id: int) -> ProjectTree:
        project = self.get_project(project_id)
        folders = self.repo.list_folders(project_id)
        reqs = self.repo.list_requirements(project_id)
        nodes = {f.id: FolderNode(f) for f in folders}
        top: list[FolderNode] = []
        for f in folders:
            (nodes[f.parent_id].children if f.parent_id in nodes else top).append(nodes[f.id])
        root_reqs: list[Requirement] = []
        for r in reqs:
            if r.folder_id in nodes:
                nodes[r.folder_id].requirements.append(r)
            else:
                root_reqs.append(r)

        def fill(node: FolderNode) -> list[Requirement]:
            acc = list(node.requirements)
            for child in node.children:
                acc.extend(fill(child))
            node.progress = _progress(acc)
            return acc

        for n in top:
            fill(n)
        return ProjectTree(project, root_reqs, top, _progress(reqs))

    # ---------------------------------------------------------------------- pastas
    def _get_folder(self, folder_id: int) -> Folder:
        f = self.repo.get_folder(folder_id)
        if f is None:
            raise NotFoundError("Pasta não encontrada.")
        return f

    def create_folder(self, project_id: int, name: str, parent_id: Optional[int] = None) -> Folder:
        self.get_project(project_id)
        name = (name or "").strip()
        if not name:
            raise ValidationError("Informe o nome da pasta.")
        if parent_id is not None and self._get_folder(parent_id).project_id != project_id:
            raise ValidationError("A pasta pai pertence a outro projeto.")
        if self.repo.sibling_name_exists(project_id, parent_id, name):
            raise ValidationError("Já existe uma pasta com esse nome neste nível.")
        fid = self.repo.insert_folder(project_id, parent_id, name)
        self._changed()
        return self._get_folder(fid)

    def rename_folder(self, folder_id: int, name: str) -> Folder:
        f = self._get_folder(folder_id)
        name = (name or "").strip()
        if not name:
            raise ValidationError("Informe o nome da pasta.")
        if self.repo.sibling_name_exists(f.project_id, f.parent_id, name, exclude_id=folder_id):
            raise ValidationError("Já existe uma pasta com esse nome neste nível.")
        self.repo.rename_folder(folder_id, name)
        self._changed()
        return self._get_folder(folder_id)

    def folder_contents(self, folder_id: int) -> tuple[int, int]:
        """(subpastas diretas, requisitos diretos)."""
        f = self._get_folder(folder_id)
        subs = [x for x in self.repo.list_folders(f.project_id) if x.parent_id == folder_id]
        reqs = [r for r in self.repo.list_requirements(f.project_id) if r.folder_id == folder_id]
        return len(subs), len(reqs)

    def delete_folder(self, folder_id: int, strategy: Optional[str] = None) -> None:
        """Pasta vazia: remove. Com conteúdo é preciso escolher:
        MOVE_TO_PARENT (padrão seguro: nada se perde) ou DELETE_ALL."""
        f = self._get_folder(folder_id)
        subs, reqs = self.folder_contents(folder_id)
        if (subs or reqs) and strategy is None:
            raise FolderNotEmptyError(
                f"A pasta contém {subs} subpasta(s) e {reqs} requisito(s). Escolha mover o conteúdo ou excluir tudo.")
        if strategy not in (None, MOVE_TO_PARENT, DELETE_ALL):
            raise ValidationError("Estratégia de exclusão inválida.")
        with self.db.transaction():
            if (subs or reqs) and strategy == MOVE_TO_PARENT:
                siblings = {x.name.lower() for x in self.repo.list_folders(f.project_id)
                            if x.parent_id == f.parent_id and x.id != folder_id}
                for child in [x for x in self.repo.list_folders(f.project_id) if x.parent_id == folder_id]:
                    new_name, n = child.name, 2
                    while new_name.lower() in siblings:
                        new_name, n = f"{child.name} ({n})", n + 1
                    if new_name != child.name:
                        self.repo.rename_folder(child.id, new_name)
                    siblings.add(new_name.lower())
                self.repo.reparent_folder_children(folder_id, f.parent_id)
                self.repo.move_folder_requirements(folder_id, f.parent_id)
            self.repo.delete_folder(folder_id)      # DELETE_ALL: cascata remove o restante
        self._changed()

    # ------------------------------------------------------------------- requisitos
    def _get_req(self, rid: int) -> Requirement:
        r = self.repo.get_requirement(rid)
        if r is None:
            raise NotFoundError("Requisito não encontrado.")
        return r

    def get_requirement(self, rid: int) -> Requirement:
        return self._get_req(rid)

    def _check_folder(self, project_id: int, folder_id: Optional[int]) -> None:
        if folder_id is not None and self._get_folder(folder_id).project_id != project_id:
            raise ValidationError("A pasta pertence a outro projeto.")

    def create_requirement(self, project_id: int, title: str, description: str = "",
                           folder_id: Optional[int] = None, due_date: Optional[date] = None,
                           category_id: Optional[int] = None) -> Requirement:
        self.get_project(project_id)
        title = (title or "").strip()
        if not title:
            raise ValidationError("Informe o título do requisito.")
        self._check_folder(project_id, folder_id)
        if category_id is not None and self.repo.get_req_category(category_id) is None:
            raise ValidationError("Categoria de requisito inexistente.")
        rid = self.repo.insert_requirement(project_id, folder_id, title, (description or "").strip(),
                                           due_date, category_id, self.clock.now())
        self._changed()
        return self._get_req(rid)

    def update_requirement(self, rid: int, title: str, description: str, due_date: Optional[date],
                           category_id: Optional[int]) -> Requirement:
        self._get_req(rid)
        title = (title or "").strip()
        if not title:
            raise ValidationError("Informe o título do requisito.")
        if category_id is not None and self.repo.get_req_category(category_id) is None:
            raise ValidationError("Categoria de requisito inexistente.")
        self.repo.update_requirement(rid, title, (description or "").strip(), due_date, category_id)
        self._changed()
        return self._get_req(rid)

    def set_requirement_status(self, rid: int, status: RequirementStatus) -> Requirement:
        self._get_req(rid)
        completed_at = self.clock.now() if status == RequirementStatus.CONCLUIDO else None
        self.repo.set_requirement_status(rid, status, completed_at)
        self._changed()
        return self._get_req(rid)

    def complete_requirement(self, rid: int) -> Requirement:
        return self.set_requirement_status(rid, RequirementStatus.CONCLUIDO)

    def move_requirement(self, rid: int, folder_id: Optional[int]) -> Requirement:
        r = self._get_req(rid)
        self._check_folder(r.project_id, folder_id)
        self.repo.move_requirement(rid, folder_id)
        self._changed()
        return self._get_req(rid)

    def delete_requirement(self, rid: int) -> None:
        self._get_req(rid)
        self.repo.delete_requirement(rid)
        self._changed()

    # ------------------------------------------------------------------ comentários
    def add_comment(self, rid: int, body: str) -> RequirementComment:
        self._get_req(rid)
        body = (body or "").strip()
        if not body:
            raise ValidationError("O comentário não pode ser vazio.")
        cid = self.repo.add_comment(rid, body, self.clock.now())
        self._changed()
        return next(c for c in self.repo.list_comments(rid) if c.id == cid)

    def comments(self, rid: int) -> list[RequirementComment]:
        return self.repo.list_comments(rid)

    # ---------------------------------------------------------- categorias de requisito
    def list_requirement_categories(self) -> list[Category]:
        return self.repo.list_req_categories()

    def create_requirement_category(self, name: str) -> Category:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Informe o nome da categoria.")
        try:
            cid = self.repo.add_req_category(name)
        except sqlite3.IntegrityError:
            raise ValidationError("Já existe uma categoria com esse nome.")
        self._changed()
        return self.repo.get_req_category(cid)

    def delete_requirement_category(self, cid: int) -> None:
        cat = self.repo.get_req_category(cid)
        if cat is None:
            raise NotFoundError("Categoria não encontrada.")
        if cat.is_default:
            raise BusinessRuleError("Categorias pré-cadastradas não podem ser excluídas.")
        self.repo.delete_req_category(cid)
        self._changed()
