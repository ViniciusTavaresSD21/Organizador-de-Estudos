"""Registros acadêmicos: cursos, disciplinas (professores e horários) e boletins (notas). Só armazenamento."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QTime
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QInputDialog, QLineEdit,
                               QListWidget, QTextEdit, QTimeEdit, QVBoxLayout, QWidget)

from ...domain.dates import WEEKDAYS_PT, fmt_date
from ...domain.models import PeriodKind
from ..widgets.common import (BaseDialog, Card, PageHeader, button, confirm, date_edit, guarded, label, to_date,
                              to_qdate)
from .base import Page, fill_table, make_table, selected_id
from .projects import combo_select


# ======================================================================= cursos
class CourseDialog(BaseDialog):
    def __init__(self, ctx, parent, course=None):
        super().__init__(parent, "Editar curso" if course else "Novo curso")
        self.ctx, self.course = ctx, course
        form = QFormLayout()
        self.name = QLineEdit(course.name if course else "")
        self.inst = QLineEdit(course.institution if course else "")
        self.period = QLineEdit(course.period if course else "")
        self.period.setPlaceholderText("Ex.: 2026, 2026/1, 3º período")
        self.desc = QTextEdit(course.description if course else "")
        self.desc.setFixedHeight(80)
        form.addRow("Nome *", self.name)
        form.addRow("Instituição", self.inst)
        form.addRow("Ano ou período", self.period)
        form.addRow("Descrição", self.desc)
        self.body.addLayout(form)

    def validate(self) -> None:
        a = (self.name.text(), self.inst.text(), self.desc.toPlainText(), self.period.text())
        if self.course:
            self.ctx.academic.update_course(self.course.id, *a)
        else:
            self.ctx.academic.create_course(*a)


class CoursesPage(Page):
    KEY, TITLE = "cursos", "Cursos"
    TOPICS = ("academic", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        h = PageHeader("Cursos", "Registro de cursos e instituições")
        h.add_action(button("+ Novo curso", "primary", self.on_new))
        self.body.addWidget(h)
        self.table = make_table(["Curso", "Instituição", "Ano/Período", "Disciplinas", "Descrição"], stretch=4, min_height=360)
        self.table.doubleClicked.connect(lambda _: self.on_edit())
        self.body.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(button("Editar", None, self.on_edit))
        row.addWidget(button("Excluir", "danger", self.on_delete))
        row.addStretch(1)
        self.body.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        cs = self.ctx.academic.list_courses()
        fill_table(self.table, [[c.name, c.institution or "—", c.period or "—",
                                 self.ctx.academic.repo.count_disciplines_of_course(c.id), c.description or "—"] for c in cs],
                   ids=[c.id for c in cs])

    @guarded
    def on_new(self) -> None:
        if CourseDialog(self.ctx, self).exec():
            self.toast("Curso cadastrado")

    @guarded
    def on_edit(self) -> None:
        cid = selected_id(self.table)
        if cid is None:
            return self.toast("Selecione um curso", "warn")
        if CourseDialog(self.ctx, self, self.ctx.academic.get_course(cid)).exec():
            self.toast("Curso atualizado")

    @guarded
    def on_delete(self) -> None:
        cid = selected_id(self.table)
        if cid is None:
            return self.toast("Selecione um curso", "warn")
        c = self.ctx.academic.get_course(cid)
        n = self.ctx.academic.repo.count_disciplines_of_course(cid)
        if confirm(self, "Excluir curso", f"Excluir o curso “{c.name}”?", "Excluir", danger=True,
                   detail=f"As {n} disciplina(s) e suas notas permanecem, apenas sem vínculo com o curso." if n else ""):
            self.ctx.academic.delete_course(cid)
            self.toast("Curso excluído", "warn")


# ================================================================== disciplinas
class TeachersDialog(BaseDialog):
    def __init__(self, ctx, parent):
        super().__init__(parent, "Professores", ok_text="Fechar", min_width=520)
        self.cancel_btn.hide()
        self.ctx = ctx
        self.table = make_table(["Nome", "E-mail", "Observações"], stretch=2, min_height=200)
        self.body.addWidget(self.table)
        row = QHBoxLayout()
        row.addWidget(button("+ Novo", "primary", self.on_new))
        row.addWidget(button("Editar", None, self.on_edit))
        row.addWidget(button("Excluir", "danger", self.on_delete))
        row.addStretch(1)
        self.body.addLayout(row)
        self.load()

    def load(self) -> None:
        ts = self.ctx.academic.list_teachers()
        fill_table(self.table, [[t.name, t.email or "—", t.notes or "—"] for t in ts], ids=[t.id for t in ts])

    def _ask(self, teacher=None):
        d = BaseDialog(self, "Professor")
        f = QFormLayout()
        name, email, notes = QLineEdit(teacher.name if teacher else ""), QLineEdit(teacher.email if teacher else ""), \
            QLineEdit(teacher.notes if teacher else "")
        f.addRow("Nome *", name)
        f.addRow("E-mail", email)
        f.addRow("Observações", notes)
        d.body.addLayout(f)

        def validate():
            if teacher:
                self.ctx.academic.update_teacher(teacher.id, name.text(), email.text(), notes.text())
            else:
                self.ctx.academic.create_teacher(name.text(), email.text(), notes.text())
        d.validate = validate
        if d.exec():
            self.load()

    @guarded
    def on_new(self) -> None:
        self._ask()

    @guarded
    def on_edit(self) -> None:
        tid = selected_id(self.table)
        if tid:
            self._ask(next(t for t in self.ctx.academic.list_teachers() if t.id == tid))

    @guarded
    def on_delete(self) -> None:
        tid = selected_id(self.table)
        if tid and confirm(self, "Excluir professor", "Excluir este professor? As disciplinas ficam sem professor.",
                           "Excluir", danger=True):
            self.ctx.academic.delete_teacher(tid)
            self.load()


class DisciplineDialog(BaseDialog):
    def __init__(self, ctx, parent, discipline=None):
        super().__init__(parent, "Editar disciplina" if discipline else "Nova disciplina", min_width=560)
        self.ctx, self.disc = ctx, discipline
        form = QFormLayout()
        self.name = QLineEdit(discipline.name if discipline else "")
        self.course = QComboBox()
        self.course.addItem("— sem curso —", None)
        for c in ctx.academic.list_courses():
            self.course.addItem(c.name, c.id)
        self.teacher = QComboBox()
        self._load_teachers()
        self.workload = QDoubleSpinBox()
        self.workload.setRange(0, 10000)
        self.workload.setSuffix(" h")
        self.workload.setSpecialValueText("não informada")
        self.desc = QTextEdit(discipline.description if discipline else "")
        self.desc.setFixedHeight(64)
        trow = QHBoxLayout()
        trow.addWidget(self.teacher, 1)
        trow.addWidget(button("+ Novo", "ghost", self._new_teacher))
        form.addRow("Nome *", self.name)
        form.addRow("Curso", self.course)
        form.addRow("Professor", trow)
        form.addRow("Carga horária", self.workload)
        form.addRow("Descrição", self.desc)
        self.body.addLayout(form)
        self.body.addWidget(label("Horários das aulas", "h2"))
        self.sched = QListWidget()
        self.sched.setMinimumHeight(90)
        self.sched.setMaximumHeight(120)
        self.body.addWidget(self.sched)
        add = QHBoxLayout()
        self.wd = QComboBox()
        for i, n in enumerate(WEEKDAYS_PT):
            self.wd.addItem(n, i)
        self.t1, self.t2 = QTimeEdit(QTime(8, 0)), QTimeEdit(QTime(10, 0))
        for t in (self.t1, self.t2):
            t.setDisplayFormat("HH:mm")
        self.room = QLineEdit()
        self.room.setPlaceholderText("Sala")
        for w in (self.wd, self.t1, self.t2, self.room):
            add.addWidget(w)
        add.addWidget(button("+", "primary", self._add_sched))
        add.addWidget(button("−", "danger", self._del_sched))
        self.body.addLayout(add)
        self.schedules: list[tuple] = []
        if discipline:
            combo_select(self.course, discipline.course_id)
            combo_select(self.teacher, discipline.teacher_id)
            self.workload.setValue(discipline.workload_hours or 0)
            for s in ctx.academic.schedules(discipline.id):
                self.schedules.append((s.weekday, s.start_time, s.end_time, s.room))
        self._show_sched()

    def _load_teachers(self) -> None:
        cur = self.teacher.currentData()
        self.teacher.clear()
        self.teacher.addItem("— sem professor —", None)
        for t in self.ctx.academic.list_teachers():
            self.teacher.addItem(t.name, t.id)
        combo_select(self.teacher, cur)

    def _new_teacher(self) -> None:
        name, ok = QInputDialog.getText(self, "Novo professor", "Nome:")
        if ok:
            try:
                t = self.ctx.academic.create_teacher(name)
            except Exception as exc:     # noqa: BLE001
                from ..widgets.common import show_error
                show_error(self, exc)
                return
            self._load_teachers()
            combo_select(self.teacher, t.id)

    def _show_sched(self) -> None:
        self.sched.clear()
        for wd, a, b, room in self.schedules:
            self.sched.addItem(f"{WEEKDAYS_PT[wd]}  {a} – {b}" + (f"  •  {room}" if room else ""))

    def _add_sched(self) -> None:
        self.schedules.append((self.wd.currentData(), self.t1.time().toString("HH:mm"),
                               self.t2.time().toString("HH:mm"), self.room.text().strip()))
        self._show_sched()

    def _del_sched(self) -> None:
        r = self.sched.currentRow()
        if r >= 0:
            self.schedules.pop(r)
            self._show_sched()

    def validate(self) -> None:
        wl = self.workload.value() or None
        if self.disc:
            self.ctx.academic.update_discipline(self.disc.id, self.name.text(), self.course.currentData(),
                                                self.desc.toPlainText(), wl, self.teacher.currentData(), self.schedules)
        else:
            self.ctx.academic.create_discipline(self.name.text(), self.course.currentData(), self.desc.toPlainText(), wl,
                                                self.teacher.currentData(), self.schedules)


class DisciplinesPage(Page):
    KEY, TITLE = "disciplinas", "Disciplinas"
    TOPICS = ("academic", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        h = PageHeader("Disciplinas", "Disciplinas com professor, carga horária e horários")
        h.add_action(button("Professores…", None, self.on_teachers))
        h.add_action(button("+ Nova disciplina", "primary", self.on_new))
        self.body.addWidget(h)
        self.table = make_table(["Disciplina", "Curso", "Professor", "Carga horária", "Horários"], stretch=4, min_height=360)
        self.table.doubleClicked.connect(lambda _: self.on_edit())
        self.body.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(button("Editar", None, self.on_edit))
        row.addWidget(button("Excluir", "danger", self.on_delete))
        row.addStretch(1)
        self.body.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        scheds: dict[int, list] = {}
        for s in self.ctx.academic.schedules():
            scheds.setdefault(s.discipline_id, []).append(f"{WEEKDAYS_PT[s.weekday][:3]} {s.start_time}-{s.end_time}"
                                                          + (f" ({s.room})" if s.room else ""))
        ds = self.ctx.academic.list_disciplines()
        fill_table(self.table, [[d.name, d.course_name or "—", d.teacher_name or "—",
                                 "—" if d.workload_hours is None else f"{d.workload_hours:g} h",
                                 "; ".join(scheds.get(d.id, [])) or "—"] for d in ds], ids=[d.id for d in ds])

    @guarded
    def on_new(self) -> None:
        if DisciplineDialog(self.ctx, self).exec():
            self.toast("Disciplina cadastrada")

    @guarded
    def on_edit(self) -> None:
        did = selected_id(self.table)
        if did is None:
            return self.toast("Selecione uma disciplina", "warn")
        if DisciplineDialog(self.ctx, self, self.ctx.academic.get_discipline(did)).exec():
            self.toast("Disciplina atualizada")

    @guarded
    def on_delete(self) -> None:
        did = selected_id(self.table)
        if did is None:
            return self.toast("Selecione uma disciplina", "warn")
        d = self.ctx.academic.get_discipline(did)
        n = self.ctx.academic.repo.count_grades_of_discipline(did)
        if confirm(self, "Excluir disciplina", f"Excluir a disciplina “{d.name}”?", "Excluir", danger=True,
                   detail=(f"As {n} nota(s) registradas nela também serão excluídas. " if n else "") +
                          "Os estudos vinculados permanecem no histórico, sem disciplina."):
            self.ctx.academic.delete_discipline(did)
            self.toast("Disciplina excluída", "warn")

    @guarded
    def on_teachers(self) -> None:
        TeachersDialog(self.ctx, self).exec()
        self.refresh()


# ===================================================================== boletins
class GradeDialog(BaseDialog):
    def __init__(self, ctx, parent, grade=None):
        super().__init__(parent, "Editar nota" if grade else "Nova nota")
        self.ctx, self.grade = ctx, grade
        form = QFormLayout()
        self.value = QDoubleSpinBox()
        self.value.setRange(0, 1000)
        self.value.setDecimals(2)
        self.disc = QComboBox()
        for d in ctx.academic.list_disciplines():
            self.disc.addItem(d.name + (f" — {d.course_name}" if d.course_name else ""), d.id)
        self.period = QComboBox()
        self._load_periods()
        self.day = date_edit(grade.grade_date if grade else ctx.clock.today())
        self.notes = QTextEdit(grade.notes if grade else "")
        self.notes.setFixedHeight(70)
        prow = QHBoxLayout()
        prow.addWidget(self.period, 1)
        prow.addWidget(button("+ Novo período", "ghost", self._new_period))
        form.addRow("Valor *", self.value)
        form.addRow("Disciplina *", self.disc)
        form.addRow("Período avaliativo", prow)
        form.addRow("Data", self.day)
        form.addRow("Observações", self.notes)
        self.body.addLayout(form)
        self.body.addWidget(label("Registro apenas informativo: sem pesos, médias ou situação (aprovado/reprovado).", "muted", wrap=True))
        if grade:
            self.value.setValue(grade.value)
            combo_select(self.disc, grade.discipline_id)
            combo_select(self.period, grade.period_id)
        if not ctx.academic.list_disciplines():
            self.ok_btn.setEnabled(False)
            self.body.addWidget(label("Cadastre uma disciplina antes de registrar notas.", "muted"))

    def _load_periods(self) -> None:
        cur = self.period.currentData()
        self.period.clear()
        self.period.addItem("— sem período —", None)
        for p in self.ctx.academic.list_periods():
            self.period.addItem(f"{p.name}  ({p.kind.label})", p.id)
        combo_select(self.period, cur)

    def _new_period(self) -> None:
        d = BaseDialog(self, "Novo período avaliativo")
        f = QFormLayout()
        name = QLineEdit()
        name.setPlaceholderText("Ex.: 1º Bimestre, Módulo 2")
        kind = QComboBox()
        for k in PeriodKind:
            kind.addItem(k.label, k)
        f.addRow("Nome *", name)
        f.addRow("Tipo", kind)
        d.body.addLayout(f)
        created = {}

        def validate():
            created["p"] = self.ctx.academic.create_period(name.text(), kind.currentData())
        d.validate = validate
        if d.exec():
            self._load_periods()
            combo_select(self.period, created["p"].id)

    def validate(self) -> None:
        args = (self.value.value(), self.disc.currentData(), self.period.currentData(), to_date(self.day.date()),
                self.notes.toPlainText())
        if self.grade:
            self.ctx.academic.update_grade(self.grade.id, *args)
        else:
            self.ctx.academic.create_grade(*args)


class GradesPage(Page):
    KEY, TITLE = "boletins", "Boletins"
    TOPICS = ("academic", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        h = PageHeader("Boletins", "Registro de notas por curso, disciplina e período — sem médias nem aprovação")
        h.add_action(button("+ Nova nota", "primary", self.on_new))
        self.body.addWidget(h)
        f = Card()
        row = QHBoxLayout()
        self.course, self.disc, self.period = QComboBox(), QComboBox(), QComboBox()
        for lab, w in (("Curso", self.course), ("Disciplina", self.disc), ("Período", self.period)):
            row.addWidget(label(lab))
            row.addWidget(w, 1)
        f.lay.addLayout(row)
        self.body.addWidget(f)
        self._loading = False
        for c in (self.course, self.disc, self.period):
            c.currentIndexChanged.connect(lambda _=0: None if self._loading else self.load())
        self.count = label("", "muted")
        self.body.addWidget(self.count)
        self.table = make_table(["Data", "Curso", "Disciplina", "Período", "Nota", "Observações"], stretch=5, min_height=340)
        self.table.doubleClicked.connect(lambda _: self.on_edit())
        self.body.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(button("Editar", None, self.on_edit))
        row.addWidget(button("Excluir", "danger", self.on_delete))
        row.addStretch(1)
        self.body.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        self._loading = True
        cur = (self.course.currentData(), self.disc.currentData(), self.period.currentData())
        for combo, first in ((self.course, "Todos"), (self.disc, "Todas"), (self.period, "Todos")):
            combo.clear()
            combo.addItem(first, None)
        for c in self.ctx.academic.list_courses():
            self.course.addItem(c.name, c.id)
        for d in self.ctx.academic.list_disciplines():
            self.disc.addItem(d.name, d.id)
        for p in self.ctx.academic.list_periods():
            self.period.addItem(p.name, p.id)
        for combo, v in zip((self.course, self.disc, self.period), cur):
            combo_select(combo, v)
        self._loading = False
        self.load()

    def load(self) -> None:
        gs = self.ctx.academic.list_grades(self.course.currentData(), self.disc.currentData(), self.period.currentData())
        self.count.setText(f"{len(gs)} nota(s) registrada(s)")
        fill_table(self.table, [[fmt_date(g.grade_date), g.course_name or "—", g.discipline_name, g.period_name or "—",
                                 f"{g.value:g}", g.notes or "—"] for g in gs], ids=[g.id for g in gs])

    @guarded
    def on_new(self) -> None:
        if not self.ctx.academic.list_disciplines():
            return self.toast("Cadastre uma disciplina antes (menu Disciplinas)", "warn")
        if GradeDialog(self.ctx, self).exec():
            self.toast("Nota registrada")

    @guarded
    def on_edit(self) -> None:
        gid = selected_id(self.table)
        if gid is None:
            return self.toast("Selecione uma nota", "warn")
        if GradeDialog(self.ctx, self, self.ctx.academic.repo.get_grade(gid)).exec():
            self.toast("Nota atualizada")

    @guarded
    def on_delete(self) -> None:
        gid = selected_id(self.table)
        if gid is None:
            return self.toast("Selecione uma nota", "warn")
        if confirm(self, "Excluir nota", "Excluir esta nota?", "Excluir", danger=True):
            self.ctx.academic.delete_grade(gid)
            self.toast("Nota excluída", "warn")
