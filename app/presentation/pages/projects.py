"""Projetos de programação: pastas, subpastas, requisitos, comentários e progresso."""
from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLineEdit, QListWidget,
                               QMenu, QRadioButton, QSplitter, QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from ...application.project_service import DELETE_ALL, MOVE_TO_PARENT
from ...domain.dates import fmt_date, fmt_datetime
from ...domain.errors import FolderNotEmptyError
from ...domain.models import ProjectStatus, RequirementStatus
from .. import theme
from ..widgets.common import (AnimatedBar, BaseDialog, Card, OptionalDate, PageHeader, badge, button, clear_layout,
                              confirm, date_edit, guarded, label, show_error, to_date)
from .base import Page, fill_table, make_table, selected_id

STATUS_KIND = {ProjectStatus.NAO_INICIADO: "neutral", ProjectStatus.EM_ANDAMENTO: "info", ProjectStatus.PAUSADO: "warn",
               ProjectStatus.CONCLUIDO: "good", ProjectStatus.CANCELADO: "bad"}


def combo_select(combo: QComboBox, value) -> None:
    for i in range(combo.count()):
        if combo.itemData(i) == value:
            combo.setCurrentIndex(i)
            return


class ProjectDialog(BaseDialog):
    def __init__(self, ctx, parent, project=None):
        super().__init__(parent, "Editar projeto" if project else "Novo projeto")
        self.ctx, self.project = ctx, project
        form = QFormLayout()
        self.name = QLineEdit(project.name if project else "")
        self.desc = QTextEdit(project.description if project else "")
        self.desc.setFixedHeight(80)
        self.start = date_edit(project.start_date if project else ctx.clock.today())
        self.due = OptionalDate("Definir prazo final", project.due_date if project else None)
        self.status = QComboBox()
        for s in ProjectStatus:
            self.status.addItem(s.label, s)
        if project:
            self.status.setCurrentIndex(list(ProjectStatus).index(project.status))
        form.addRow("Nome *", self.name)
        form.addRow("Descrição", self.desc)
        form.addRow("Data de início *", self.start)
        form.addRow("Prazo final", self.due)
        form.addRow("Status", self.status)
        self.body.addLayout(form)

    def validate(self) -> None:
        args = (self.name.text(), self.desc.toPlainText(), to_date(self.start.date()), self.due.value(),
                self.status.currentData())
        if self.project:
            self.ctx.projects.update_project(self.project.id, *args)
        else:
            self.ctx.projects.create_project(*args)


class RequirementDialog(BaseDialog):
    def __init__(self, ctx, parent, project_id: int, folder_id: Optional[int], requirement=None):
        super().__init__(parent, "Editar requisito" if requirement else "Novo requisito", min_width=500)
        self.ctx, self.project_id, self.folder_id, self.req = ctx, project_id, folder_id, requirement
        form = QFormLayout()
        self.title = QLineEdit(requirement.title if requirement else "")
        self.desc = QTextEdit(requirement.description if requirement else "")
        self.desc.setFixedHeight(90)
        self.due = OptionalDate("Definir prazo", requirement.due_date if requirement else None)
        self.cat = QComboBox()
        self.cat.addItem("— sem categoria —", None)
        for c in ctx.projects.list_requirement_categories():
            self.cat.addItem(c.name, c.id)
        if requirement:
            combo_select(self.cat, requirement.category_id)
        row = QHBoxLayout()
        row.addWidget(self.cat, 1)
        row.addWidget(button("+ Nova", "ghost", self._new_category))
        form.addRow("Título *", self.title)
        form.addRow("Descrição", self.desc)
        form.addRow("Categoria", row)
        form.addRow("Prazo", self.due)
        self.body.addLayout(form)

    def _new_category(self) -> None:
        name, ok = QInputDialog.getText(self, "Nova categoria de requisito", "Nome:")
        if ok:
            try:
                c = self.ctx.projects.create_requirement_category(name)
            except Exception as exc:    # noqa: BLE001
                show_error(self, exc)
                return
            self.cat.addItem(c.name, c.id)
            combo_select(self.cat, c.id)

    def validate(self) -> None:
        if self.req:
            self.ctx.projects.update_requirement(self.req.id, self.title.text(), self.desc.toPlainText(),
                                                 self.due.value(), self.cat.currentData())
        else:
            self.ctx.projects.create_requirement(self.project_id, self.title.text(), self.desc.toPlainText(),
                                                 self.folder_id, self.due.value(), self.cat.currentData())


class CommentsDialog(BaseDialog):
    def __init__(self, ctx, parent, requirement):
        super().__init__(parent, f"Comentários — {requirement.title}", ok_text="Fechar", min_width=520)
        self.cancel_btn.hide()
        self.ctx, self.req = ctx, requirement
        self.list = QListWidget()
        self.list.setMinimumHeight(220)
        self.body.addWidget(self.list)
        self.text = QTextEdit()
        self.text.setPlaceholderText("Escreva um comentário...")
        self.text.setFixedHeight(70)
        self.body.addWidget(self.text)
        self.body.addWidget(button("Adicionar comentário", "primary", self.add))
        self.load()

    def load(self) -> None:
        self.list.clear()
        for c in self.ctx.projects.comments(self.req.id):
            self.list.addItem(f"[{fmt_datetime(c.created_at)}]  {c.body}")
        if not self.list.count():
            self.list.addItem("Sem comentários.")

    @guarded
    def add(self) -> None:
        self.ctx.projects.add_comment(self.req.id, self.text.toPlainText())
        self.text.clear()
        self.load()


class MoveDialog(BaseDialog):
    def __init__(self, ctx, parent, project_id: int, current_folder: Optional[int], paths: dict):
        super().__init__(parent, "Mover requisito", ok_text="Mover")
        self.combo = QComboBox()
        self.combo.addItem("(raiz do projeto)", None)
        for fid, path in sorted(paths.items(), key=lambda kv: kv[1].lower()):
            self.combo.addItem(path, fid)
        combo_select(self.combo, current_folder)
        self.body.addWidget(label("Mover para:"))
        self.body.addWidget(self.combo)

    def target(self) -> Optional[int]:
        return self.combo.currentData()


class DeleteFolderDialog(BaseDialog):
    def __init__(self, parent, name: str, subs: int, reqs: int):
        super().__init__(parent, "Excluir pasta", ok_text="Excluir")
        self.ok_btn.setProperty("variant", "danger")
        self.body.addWidget(label(f"A pasta “{name}” contém {subs} subpasta(s) e {reqs} requisito(s).", wrap=True))
        self.move = QRadioButton("Mover o conteúdo para a pasta acima (nada é perdido)")
        self.move.setChecked(True)
        self.all = QRadioButton("Excluir a pasta E todo o conteúdo (irreversível)")
        self.body.addWidget(self.move)
        self.body.addWidget(self.all)

    def strategy(self) -> str:
        return MOVE_TO_PARENT if self.move.isChecked() else DELETE_ALL


class ProjectsPage(Page):
    KEY, TITLE = "projetos", "Projetos"
    TOPICS = ("projects", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        self.body.addWidget(PageHeader("Projetos", "Projetos de programação com pastas, subpastas e requisitos"))
        split = QSplitter(Qt.Orientation.Horizontal)
        left = Card("Projetos")
        self.ptable = make_table(["Projeto", "Status", "Progresso"], stretch=0, min_height=300)
        self.ptable.itemSelectionChanged.connect(self.load_tree)
        left.add(self.ptable, 1)
        row = QHBoxLayout()
        row.addWidget(button("Novo", "primary", self.on_new_project))
        row.addWidget(button("Editar", None, self.on_edit_project))
        row.addWidget(button("Excluir", "danger", self.on_delete_project))
        left.lay.addLayout(row)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.detail = Card()
        self.d_title = label("Selecione um projeto", "h2")
        self.d_meta = label("", "muted", wrap=True)
        self.d_bar = AnimatedBar(self, 12)
        self.d_prog = label("", "muted")
        for w in (self.d_title, self.d_meta, self.d_bar, self.d_prog):
            self.detail.add(w)
        rl.addWidget(self.detail)

        tools = QHBoxLayout()
        self.b_folder = button("+ Pasta", None, self.on_new_folder)
        self.b_ren = button("Renomear pasta", "ghost", self.on_rename_folder)
        self.b_delf = button("Excluir pasta", "danger", self.on_delete_folder)
        self.b_req = button("+ Requisito", "primary", self.on_new_req)
        for b in (self.b_folder, self.b_ren, self.b_delf, self.b_req):
            tools.addWidget(b)
        tools.addStretch(1)
        rl.addLayout(tools)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["Pasta / Requisito", "Status", "Categoria", "Prazo", "Progresso"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setColumnWidth(0, 330)
        self.tree.setMinimumHeight(320)
        self.tree.itemDoubleClicked.connect(lambda *_: self.on_edit_req())
        rl.addWidget(self.tree, 1)
        tools2 = QHBoxLayout()
        self.b_edit = button("Editar", None, self.on_edit_req)
        self.b_status = button("Status ▾", None, self.on_status_menu)
        self.b_done = button("✓ Concluir", "primary", self.on_complete_req)
        self.b_move = button("Mover", None, self.on_move_req)
        self.b_comm = button("Comentários", None, self.on_comments)
        self.b_del = button("Excluir", "danger", self.on_delete_req)
        for b in (self.b_edit, self.b_status, self.b_done, self.b_move, self.b_comm, self.b_del):
            tools2.addWidget(b)
        tools2.addStretch(1)
        rl.addLayout(tools2)
        split.addWidget(right)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 5)
        self.body.addWidget(split, 1)
        self._project_id: Optional[int] = None
        self.refresh()

    # ----------------------------------------------------------------- dados
    def refresh(self) -> None:
        keep = selected_id(self.ptable) or self._project_id
        overview = self.ctx.projects.overview()
        fill_table(self.ptable, [[p.name, p.status.label, "—" if pr.percent is None else f"{pr.percent:.0f}%"]
                                 for p, pr in overview], ids=[p.id for p, _ in overview])
        for r in range(self.ptable.rowCount()):
            if self.ptable.item(r, 0).data(Qt.ItemDataRole.UserRole) == keep:
                self.ptable.selectRow(r)
                break
        else:
            self._project_id = None
        self.load_tree()

    def _folder_paths(self, tree) -> dict:
        out: dict[int, str] = {}

        def walk(nodes, prefix):
            for n in nodes:
                p = f"{prefix} / {n.folder.name}" if prefix else n.folder.name
                out[n.folder.id] = p
                walk(n.children, p)
        walk(tree.folders, "")
        return out

    def load_tree(self) -> None:
        pid = selected_id(self.ptable)
        self._project_id = pid
        self.tree.clear()
        enabled = pid is not None
        for b in (self.b_folder, self.b_ren, self.b_delf, self.b_req, self.b_edit, self.b_status, self.b_done,
                  self.b_move, self.b_comm, self.b_del):
            b.setEnabled(enabled)
        if pid is None:
            self.d_title.setText("Selecione um projeto")
            self.d_meta.setText("Crie um projeto à esquerda para começar a cadastrar pastas e requisitos.")
            self.d_bar.set_value(0)
            self.d_prog.setText("")
            return
        tree = self.ctx.projects.tree(pid)
        p = tree.project
        self.d_title.setText(p.name)
        self.d_meta.setText(f"{p.status.label} • início {fmt_date(p.start_date)} • prazo "
                            f"{fmt_date(p.due_date) if p.due_date else 'sem prazo final'}"
                            + (f"\n{p.description}" if p.description else ""))
        pr = tree.progress
        self.d_bar.set_value(pr.percent or 0)
        self.d_prog.setText("Sem progresso definido (nenhum requisito)" if pr.percent is None else
                            f"{pr.percent:.0f}% — {pr.done} de {pr.total} requisitos concluídos")
        self._paths = self._folder_paths(tree)

        def req_item(r) -> QTreeWidgetItem:
            it = QTreeWidgetItem([r.title, r.status.label, r.category_name or "—", fmt_date(r.due_date) if r.due_date else "—",
                                  fmt_date(r.completed_at.date()) if r.completed_at else ""])
            it.setData(0, Qt.ItemDataRole.UserRole, ("req", r.id))
            if r.status == RequirementStatus.CONCLUIDO:
                from PySide6.QtGui import QColor
                for c in range(5):
                    it.setForeground(c, QColor(theme.current().good))
            return it

        def folder_item(n) -> QTreeWidgetItem:
            prog = "—" if n.progress.percent is None else f"{n.progress.percent:.0f}% ({n.progress.done}/{n.progress.total})"
            it = QTreeWidgetItem([f"📁 {n.folder.name}", "", "", "", prog])
            it.setData(0, Qt.ItemDataRole.UserRole, ("folder", n.folder.id))
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
            for c in n.children:
                it.addChild(folder_item(c))
            for r in n.requirements:
                it.addChild(req_item(r))
            return it

        for n in tree.folders:
            self.tree.addTopLevelItem(folder_item(n))
        for r in tree.root_requirements:
            self.tree.addTopLevelItem(req_item(r))
        self.tree.expandAll()

    def _sel(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it else None

    def _sel_folder_id(self) -> Optional[int]:
        s = self._sel()
        if not s:
            return None
        if s[0] == "folder":
            return s[1]
        r = self.ctx.projects.get_requirement(s[1])
        return r.folder_id

    # ----------------------------------------------------------------- projetos
    @guarded
    def on_new_project(self) -> None:
        if ProjectDialog(self.ctx, self).exec():
            self.toast("Projeto criado")

    @guarded
    def on_edit_project(self) -> None:
        if self._project_id is None:
            return self.toast("Selecione um projeto", "warn")
        if ProjectDialog(self.ctx, self, self.ctx.projects.get_project(self._project_id)).exec():
            self.toast("Projeto atualizado")

    @guarded
    def on_delete_project(self) -> None:
        if self._project_id is None:
            return self.toast("Selecione um projeto", "warn")
        p = self.ctx.projects.get_project(self._project_id)
        pr = self.ctx.projects.project_progress(p.id)
        if confirm(self, "Excluir projeto", f"Excluir o projeto “{p.name}”?",
                   "Excluir projeto", danger=True,
                   detail=f"Serão excluídos todas as pastas e os {pr.total} requisito(s) com seus comentários. "
                          "Os estudos registrados permanecem no histórico, sem vínculo ao projeto."):
            self.ctx.projects.delete_project(p.id)
            self.toast("Projeto excluído", "warn")

    # ------------------------------------------------------------------- pastas
    @guarded
    def on_new_folder(self) -> None:
        parent = self._sel_folder_id() if self._sel() and self._sel()[0] == "folder" else None
        name, ok = QInputDialog.getText(self, "Nova pasta" if parent is None else "Nova subpasta",
                                        "Nome da pasta:" if parent is None else
                                        f"Nome da subpasta em “{self._paths.get(parent, '')}”:")
        if ok:
            self.ctx.projects.create_folder(self._project_id, name, parent)
            self.toast("Pasta criada")

    @guarded
    def on_rename_folder(self) -> None:
        s = self._sel()
        if not s or s[0] != "folder":
            return self.toast("Selecione uma pasta", "warn")
        name, ok = QInputDialog.getText(self, "Renomear pasta", "Novo nome:",
                                        text=self._paths[s[1]].split(" / ")[-1])
        if ok:
            self.ctx.projects.rename_folder(s[1], name)

    @guarded
    def on_delete_folder(self) -> None:
        s = self._sel()
        if not s or s[0] != "folder":
            return self.toast("Selecione uma pasta", "warn")
        fid = s[1]
        subs, reqs = self.ctx.projects.folder_contents(fid)
        name = self._paths[fid].split(" / ")[-1]
        strategy = None
        if subs or reqs:
            dlg = DeleteFolderDialog(self, name, subs, reqs)
            if not dlg.exec():
                return
            strategy = dlg.strategy()
            if strategy == DELETE_ALL and not confirm(self, "Confirmar exclusão", f"Excluir “{name}” e TODO o conteúdo?",
                                                      "Excluir tudo", danger=True):
                return
        elif not confirm(self, "Excluir pasta", f"Excluir a pasta vazia “{name}”?", "Excluir", danger=True):
            return
        self.ctx.projects.delete_folder(fid, strategy)
        self.toast("Pasta excluída", "warn")

    # --------------------------------------------------------------- requisitos
    @guarded
    def on_new_req(self) -> None:
        if RequirementDialog(self.ctx, self, self._project_id, self._sel_folder_id()).exec():
            self.toast("Requisito criado")

    def _sel_req(self):
        s = self._sel()
        if not s or s[0] != "req":
            self.toast("Selecione um requisito", "warn")
            return None
        return self.ctx.projects.get_requirement(s[1])

    @guarded
    def on_edit_req(self) -> None:
        r = self._sel_req()
        if r and RequirementDialog(self.ctx, self, r.project_id, r.folder_id, r).exec():
            self.toast("Requisito atualizado")

    @guarded
    def on_complete_req(self) -> None:
        r = self._sel_req()
        if r:
            self.ctx.projects.complete_requirement(r.id)
            self.toast("Requisito concluído")

    @guarded
    def on_status_menu(self) -> None:
        r = self._sel_req()
        if not r:
            return
        menu = QMenu(self)
        for st in RequirementStatus:
            act = menu.addAction(st.label)
            act.setData(st)
        chosen = menu.exec(self.b_status.mapToGlobal(self.b_status.rect().bottomLeft()))
        if chosen:
            self.ctx.projects.set_requirement_status(r.id, chosen.data())

    @guarded
    def on_move_req(self) -> None:
        r = self._sel_req()
        if r:
            dlg = MoveDialog(self.ctx, self, r.project_id, r.folder_id, self._paths)
            if dlg.exec():
                self.ctx.projects.move_requirement(r.id, dlg.target())
                self.toast("Requisito movido")

    @guarded
    def on_comments(self) -> None:
        r = self._sel_req()
        if r:
            CommentsDialog(self.ctx, self, r).exec()

    @guarded
    def on_delete_req(self) -> None:
        r = self._sel_req()
        if r and confirm(self, "Excluir requisito", f"Excluir o requisito “{r.title}” e seus comentários?",
                         "Excluir", danger=True):
            self.ctx.projects.delete_requirement(r.id)
            self.toast("Requisito excluído", "warn")
