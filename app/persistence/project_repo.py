from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Optional

from ..domain.dates import d2s, dt2s, s2dt, to_date
from ..domain.models import (Category, Folder, Project, ProjectStatus, Requirement,
                             RequirementComment, RequirementStatus)
from .base import Repository


def _project(r: sqlite3.Row) -> Project:
    return Project(r["id"], r["name"], r["description"], to_date(r["start_date"]),
                   to_date(r["due_date"]), ProjectStatus(r["status"]))


def _folder(r: sqlite3.Row) -> Folder:
    return Folder(r["id"], r["project_id"], r["parent_id"], r["name"])


_REQ_SELECT = ("SELECT r.*, c.name AS category_name FROM requirements r "
               "LEFT JOIN requirement_categories c ON c.id = r.category_id")


def _req(r: sqlite3.Row) -> Requirement:
    return Requirement(r["id"], r["project_id"], r["folder_id"], r["title"], r["description"],
                       RequirementStatus(r["status"]), to_date(r["due_date"]), r["category_id"],
                       r["category_name"], s2dt(r["completed_at"]))


class ProjectRepository(Repository):
    # --------------------------------------------------------------- projetos
    def insert_project(self, name: str, description: str, start: date, due: Optional[date],
                       status: ProjectStatus) -> int:
        return self.db.execute(
            "INSERT INTO projects (name, description, start_date, due_date, status) VALUES (?, ?, ?, ?, ?)",
            (name, description, d2s(start), d2s(due), status.value)).lastrowid

    def update_project(self, pid: int, name: str, description: str, start: date, due: Optional[date],
                       status: ProjectStatus) -> None:
        self.db.execute(
            "UPDATE projects SET name = ?, description = ?, start_date = ?, due_date = ?, status = ? WHERE id = ?",
            (name, description, d2s(start), d2s(due), status.value, pid))

    def delete_project(self, pid: int) -> None:
        self.db.execute("DELETE FROM projects WHERE id = ?", (pid,))

    def get_project(self, pid: int) -> Optional[Project]:
        r = self.db.query_one("SELECT * FROM projects WHERE id = ?", (pid,))
        return _project(r) if r else None

    def list_projects(self, status: Optional[ProjectStatus] = None) -> list[Project]:
        if status:
            rows = self.db.query_all("SELECT * FROM projects WHERE status = ? ORDER BY name COLLATE NOCASE",
                                     (status.value,))
        else:
            rows = self.db.query_all("SELECT * FROM projects ORDER BY name COLLATE NOCASE")
        return [_project(r) for r in rows]

    def projects_due_between(self, start: date, end: date, only_open: bool = False) -> list[Project]:
        sql = "SELECT * FROM projects WHERE due_date BETWEEN ? AND ?"
        if only_open:
            sql += " AND status NOT IN ('concluido','cancelado')"
        return [_project(r) for r in self.db.query_all(sql + " ORDER BY due_date", (d2s(start), d2s(end)))]

    # ----------------------------------------------------------------- pastas
    def insert_folder(self, project_id: int, parent_id: Optional[int], name: str) -> int:
        return self.db.execute("INSERT INTO folders (project_id, parent_id, name) VALUES (?, ?, ?)",
                               (project_id, parent_id, name)).lastrowid

    def rename_folder(self, folder_id: int, name: str) -> None:
        self.db.execute("UPDATE folders SET name = ? WHERE id = ?", (name, folder_id))

    def reparent_folder_children(self, folder_id: int, new_parent: Optional[int]) -> None:
        self.db.execute("UPDATE folders SET parent_id = ? WHERE parent_id = ?", (new_parent, folder_id))

    def move_folder_requirements(self, folder_id: int, new_folder: Optional[int]) -> None:
        self.db.execute("UPDATE requirements SET folder_id = ? WHERE folder_id = ?", (new_folder, folder_id))

    def delete_folder(self, folder_id: int) -> None:
        self.db.execute("DELETE FROM folders WHERE id = ?", (folder_id,))

    def get_folder(self, folder_id: int) -> Optional[Folder]:
        r = self.db.query_one("SELECT * FROM folders WHERE id = ?", (folder_id,))
        return _folder(r) if r else None

    def list_folders(self, project_id: int) -> list[Folder]:
        return [_folder(r) for r in self.db.query_all(
            "SELECT * FROM folders WHERE project_id = ? ORDER BY name COLLATE NOCASE", (project_id,))]

    def sibling_name_exists(self, project_id: int, parent_id: Optional[int], name: str,
                            exclude_id: Optional[int] = None) -> bool:
        sql = "SELECT 1 FROM folders WHERE project_id = ? AND name = ? COLLATE NOCASE AND "
        params: list = [project_id, name]
        if parent_id is None:
            sql += "parent_id IS NULL"
        else:
            sql += "parent_id = ?"
            params.append(parent_id)
        if exclude_id:
            sql += " AND id <> ?"
            params.append(exclude_id)
        return self.db.query_one(sql, params) is not None

    # -------------------------------------------------------------- requisitos
    def insert_requirement(self, project_id: int, folder_id: Optional[int], title: str, description: str,
                           due: Optional[date], category_id: Optional[int], now: datetime) -> int:
        return self.db.execute(
            "INSERT INTO requirements (project_id, folder_id, title, description, status, due_date, "
            "category_id, created_at) VALUES (?, ?, ?, ?, 'pendente', ?, ?, ?)",
            (project_id, folder_id, title, description, d2s(due), category_id, dt2s(now))).lastrowid

    def update_requirement(self, rid: int, title: str, description: str, due: Optional[date],
                           category_id: Optional[int]) -> None:
        self.db.execute("UPDATE requirements SET title = ?, description = ?, due_date = ?, category_id = ? "
                        "WHERE id = ?", (title, description, d2s(due), category_id, rid))

    def set_requirement_status(self, rid: int, status: RequirementStatus, completed_at: Optional[datetime]) -> None:
        self.db.execute("UPDATE requirements SET status = ?, completed_at = ? WHERE id = ?",
                        (status.value, dt2s(completed_at), rid))

    def move_requirement(self, rid: int, folder_id: Optional[int]) -> None:
        self.db.execute("UPDATE requirements SET folder_id = ? WHERE id = ?", (folder_id, rid))

    def delete_requirement(self, rid: int) -> None:
        self.db.execute("DELETE FROM requirements WHERE id = ?", (rid,))

    def get_requirement(self, rid: int) -> Optional[Requirement]:
        r = self.db.query_one(_REQ_SELECT + " WHERE r.id = ?", (rid,))
        return _req(r) if r else None

    def list_requirements(self, project_id: int) -> list[Requirement]:
        return [_req(r) for r in self.db.query_all(
            _REQ_SELECT + " WHERE r.project_id = ? ORDER BY r.created_at, r.id", (project_id,))]

    def requirements_due_between(self, start: date, end: date, only_open: bool = False) -> list[Requirement]:
        sql = _REQ_SELECT + " WHERE r.due_date BETWEEN ? AND ?"
        if only_open:
            sql += " AND r.status <> 'concluido'"
        return [_req(r) for r in self.db.query_all(sql + " ORDER BY r.due_date", (d2s(start), d2s(end)))]

    # ------------------------------------------------------------ comentários
    def add_comment(self, rid: int, body: str, now: datetime) -> int:
        return self.db.execute("INSERT INTO requirement_comments (requirement_id, body, created_at) VALUES (?, ?, ?)",
                               (rid, body, dt2s(now))).lastrowid

    def list_comments(self, rid: int) -> list[RequirementComment]:
        return [RequirementComment(r["id"], r["requirement_id"], r["body"], s2dt(r["created_at"]))
                for r in self.db.query_all(
                    "SELECT * FROM requirement_comments WHERE requirement_id = ? ORDER BY created_at, id", (rid,))]

    def delete_comment(self, cid: int) -> None:
        self.db.execute("DELETE FROM requirement_comments WHERE id = ?", (cid,))

    # ------------------------------------------------------ categorias de requisito
    def list_req_categories(self) -> list[Category]:
        return [Category(r["id"], r["name"], None, bool(r["is_default"])) for r in self.db.query_all(
            "SELECT * FROM requirement_categories ORDER BY is_default DESC, name COLLATE NOCASE")]

    def add_req_category(self, name: str) -> int:
        return self.db.execute("INSERT INTO requirement_categories (name, is_default) VALUES (?, 0)",
                               (name,)).lastrowid

    def delete_req_category(self, cid: int) -> None:
        self.db.execute("DELETE FROM requirement_categories WHERE id = ?", (cid,))

    def get_req_category(self, cid: int) -> Optional[Category]:
        r = self.db.query_one("SELECT * FROM requirement_categories WHERE id = ?", (cid,))
        return Category(r["id"], r["name"], None, bool(r["is_default"])) if r else None
