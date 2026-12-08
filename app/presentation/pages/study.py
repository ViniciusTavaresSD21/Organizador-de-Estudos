"""Tela de Estudos: cronômetro, formulário de encerramento e categorias."""
from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QTextEdit, QVBoxLayout, QWidget)

from ...application.study_service import StudyForm
from ...domain.dates import fmt_clock, fmt_hm, fmt_time
from ...domain.models import SessionState
from .. import theme
from ..widgets.charts import HBarChart
from ..widgets.common import (BaseDialog, Card, PageHeader, badge, button, clear_layout, confirm, guarded, label,
                              repolish, show_error)
from .base import Page, fill_table, make_table


class EntryForm(QWidget):
    """Campos do estudo (usado ao encerrar a sessão e ao editar registros)."""

    def __init__(self, ctx, entry=None, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(10)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Ex.: Listas e dicionários em Python")
        self.description = QTextEdit()
        self.description.setFixedHeight(64)
        self.content = QTextEdit()
        self.content.setFixedHeight(84)
        self.category = QComboBox()
        self.project = QComboBox()
        self.discipline = QComboBox()
        self.reload_choices()
        cat_row = QHBoxLayout()
        cat_row.addWidget(self.category, 1)
        cat_row.addWidget(button("+ Nova", "ghost", self._new_category))
        form.addRow("Título *", self.title)
        form.addRow("Descrição", self.description)
        form.addRow("Conteúdo estudado", self.content)
        form.addRow("Categoria *", cat_row)
        form.addRow("Projeto (opcional)", self.project)
        form.addRow("Disciplina (opcional)", self.discipline)
        if entry is not None:
            self.title.setText(entry.title)
            self.description.setPlainText(entry.description)
            self.content.setPlainText(entry.content)
            self._select(self.category, entry.category_id)
            self._select(self.project, entry.project_id)
            self._select(self.discipline, entry.discipline_id)

    @staticmethod
    def _select(combo: QComboBox, value) -> None:
        for i in range(combo.count()):
            if combo.itemData(i) == value:
                combo.setCurrentIndex(i)
                return

    def reload_choices(self) -> None:
        cur = (self.category.currentData(), self.project.currentData(), self.discipline.currentData())
        self.category.clear()
        for c in self.ctx.study.list_categories():
            self.category.addItem(c.name, c.id)
        self.project.clear()
        self.project.addItem("— nenhum —", None)
        for p in self.ctx.projects.list_projects():
            self.project.addItem(p.name, p.id)
        self.discipline.clear()
        self.discipline.addItem("— nenhuma —", None)
        for d in self.ctx.academic.list_disciplines():
            self.discipline.addItem(d.name + (f" ({d.course_name})" if d.course_name else ""), d.id)
        for combo, value in zip((self.category, self.project, self.discipline), cur):
            if value is not None:
                self._select(combo, value)

    def _new_category(self) -> None:
        name, ok = QInputDialog.getText(self, "Nova categoria", "Nome da categoria:")
        if ok:
            try:
                cat = self.ctx.study.create_category(name)
            except Exception as exc:     # noqa: BLE001
                show_error(self, exc)
                return
            self.reload_choices()
            self._select(self.category, cat.id)

    def values(self) -> StudyForm:
        return StudyForm(self.title.text(), self.category.currentData() or 0, self.description.toPlainText(),
                         self.content.toPlainText(), self.project.currentData(), self.discipline.currentData())


class FinishDialog(QDialog):
    SAVED, DISCARDED, BACK = 1, 2, 0

    def __init__(self, ctx, parent, seconds: float):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Encerrar sessão de estudo")
        self.setModal(True)
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(12)
        lay.addWidget(label("Sessão encerrada", "h2"))
        row = QHBoxLayout()
        row.addWidget(label("Tempo calculado pelo cronômetro:", "muted"))
        t = label(fmt_clock(seconds), "h2")
        t.setProperty("role", "h2")
        row.addWidget(t)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(label("O tempo não pode ser editado. Tempo em pausa não foi contabilizado.", "muted", wrap=True))
        self.form = EntryForm(ctx)
        lay.addWidget(self.form)
        btns = QHBoxLayout()
        self.discard_btn = button("Descartar", "danger", self._discard)
        self.back_btn = button("Voltar ao cronômetro", None, self._back)
        self.save_btn = button("Salvar estudo", "primary", self._save)
        btns.addWidget(self.discard_btn)
        btns.addStretch(1)
        btns.addWidget(self.back_btn)
        btns.addWidget(self.save_btn)
        lay.addLayout(btns)
        self.result_code = self.BACK

    def _save(self) -> None:
        try:
            self.ctx.study.save(self.form.values())
        except Exception as exc:     # noqa: BLE001
            show_error(self, exc)
            return
        self.result_code = self.SAVED
        self.accept()

    def _discard(self) -> None:
        if confirm(self, "Descartar sessão", "Descartar esta sessão sem salvar? O tempo estudado será perdido.",
                   "Descartar", danger=True):
            try:
                self.ctx.study.discard_finished()
            except Exception as exc:     # noqa: BLE001
                show_error(self, exc)
                return
            self.result_code = self.DISCARDED
            self.accept()

    def _back(self) -> None:
        self.result_code = self.BACK
        self.reject()

    def reject(self) -> None:       # fechar no X: nada é perdido, a sessão volta pausada
        self.result_code = self.BACK
        super().reject()


class StudyPage(Page):
    KEY, TITLE = "estudos", "Estudos"
    TOPICS = ("session", "study", "projects", "academic", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        head = PageHeader("Estudos", "Registre o tempo dedicado a cada estudo com o cronômetro")
        self.body.addWidget(head)

        top = QHBoxLayout()
        top.setSpacing(16)
        self.timer_card = Card()
        self.state_badge = badge("Parado", "neutral")
        self.clock = label("00:00:00", "clock")
        self.clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint = label("Clique em Iniciar para começar uma sessão.", "muted", wrap=True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.timer_card.add(self.state_badge)
        self.timer_card.lay.setAlignment(self.state_badge, Qt.AlignmentFlag.AlignHCenter)
        self.timer_card.add(self.clock)
        self.timer_card.add(self.hint)
        row = QHBoxLayout()
        self.b_start = button("▶  Iniciar", "primary", self.on_start)
        self.b_pause = button("⏸  Pausar", None, self.on_pause)
        self.b_resume = button("▶  Retomar", "primary", self.on_resume)
        self.b_cancel = button("✕  Cancelar", "danger", self.on_cancel)
        self.b_stop = button("■  Encerrar", None, self.on_stop)
        for b in (self.b_start, self.b_pause, self.b_resume, self.b_stop, self.b_cancel):
            row.addWidget(b)
        self.timer_card.lay.addLayout(row)
        top.addWidget(self.timer_card, 3)

        self.today_card = Card("Hoje")
        self.today_total = label("0min", "big")
        self.today_goal = label("", "muted", wrap=True)
        self.today_table = make_table(["Hora", "Título", "Duração"], stretch=1, min_height=140)
        self.today_card.add(self.today_total)
        self.today_card.add(self.today_goal)
        self.today_card.add(self.today_table, 1)
        top.addWidget(self.today_card, 2)
        self.body.addLayout(top)

        self.cat_card = Card("Categorias")
        row = QHBoxLayout()
        self.cat_combo_label = label("Estatísticas do mês por categoria", "muted")
        row.addWidget(self.cat_combo_label, 1)
        row.addWidget(button("+ Nova categoria", None, self.on_new_category))
        self.cat_card.lay.addLayout(row)
        self.cat_chart = HBarChart(fmt=lambda v: fmt_hm(v))
        self.cat_card.add(self.cat_chart)
        self.body.addWidget(self.cat_card)
        self.body.addStretch(1)

        self.tick = QTimer(self)
        self.tick.setInterval(250)
        self.tick.timeout.connect(self.update_clock)
        self.tick.start()
        self.refresh()

    # ------------------------------------------------------------------ exibição
    def update_clock(self) -> None:
        if not self.isVisible():
            return
        view = self.ctx.study.current()
        self.clock.setText(fmt_clock(view.elapsed_seconds) if view else "00:00:00")

    def refresh(self) -> None:
        view = self.ctx.study.current()
        state = view.state if view else None
        names = {None: ("Parado", "neutral"), SessionState.RUNNING: ("Em andamento", "good"),
                 SessionState.PAUSED: ("Pausada", "warn"), SessionState.FINISHING: ("Encerrando", "info")}
        txt, kind = names[state]
        self.state_badge.setText(txt)
        self.state_badge.setProperty("badge", kind)
        repolish(self.state_badge)
        self.b_start.setEnabled(view is None)
        self.b_pause.setEnabled(state == SessionState.RUNNING)
        self.b_resume.setEnabled(state == SessionState.PAUSED)
        self.b_stop.setEnabled(state in (SessionState.RUNNING, SessionState.PAUSED))
        self.b_cancel.setEnabled(view is not None)
        self.b_pause.setVisible(state != SessionState.PAUSED)
        self.b_resume.setVisible(state == SessionState.PAUSED)
        self.hint.setText({
            None: "Clique em Iniciar para começar uma sessão.",
            SessionState.RUNNING: f"Iniciada às {fmt_time(view.started_at) if view else ''}. Só uma sessão por vez.",
            SessionState.PAUSED: "Em pausa: o tempo parado não é contabilizado.",
            SessionState.FINISHING: "Preencha o formulário para salvar ou descartar."}[state])
        self.update_clock()

        today = self.ctx.clock.today()
        hist = self.ctx.study.history("dia", today)
        self.today_total.setText(fmt_hm(hist.total_seconds))
        target = self.ctx.goals.target_seconds_for(today)
        self.today_goal.setText("Sem meta diária para hoje." if target is None else
                                f"Meta de hoje: {fmt_hm(target)} — {self.ctx.goals.day_status(today).label}")
        fill_table(self.today_table, [[fmt_time(e.ended_at), e.title, fmt_hm(e.duration_seconds)] for e in hist.entries])
        stats = self.ctx.study.category_stats("mes", today)
        self.cat_chart.set_data([(n, s) for _, n, s, _c in stats], animate=False)

    # ------------------------------------------------------------------ ações
    @guarded
    def on_start(self) -> None:
        self.ctx.study.start()
        self.toast("Sessão iniciada", "good")

    @guarded
    def on_pause(self) -> None:
        self.ctx.study.pause()
        self.toast("Sessão pausada", "info")

    @guarded
    def on_resume(self) -> None:
        self.ctx.study.resume()
        self.toast("Sessão retomada", "good")

    @guarded
    def on_cancel(self) -> None:
        if confirm(self, "Cancelar sessão", "Cancelar descarta a sessão sem salvar nenhum registro. Continuar?",
                   "Cancelar sessão", danger=True):
            self.ctx.study.cancel()
            self.toast("Sessão descartada", "warn")

    @guarded
    def on_stop(self) -> None:
        view = self.ctx.study.stop()
        self.finish_flow(view.elapsed_seconds)

    def finish_flow(self, seconds: float) -> None:
        dlg = FinishDialog(self.ctx, self, seconds)
        dlg.exec()
        if dlg.result_code == FinishDialog.SAVED:
            self.toast("Estudo salvo no histórico", "good")
        elif dlg.result_code == FinishDialog.DISCARDED:
            self.toast("Sessão descartada", "warn")
        else:
            self.ctx.study.reopen_after_form()
            self.toast("Sessão mantida em pausa", "info")

    @guarded
    def on_new_category(self) -> None:
        name, ok = QInputDialog.getText(self, "Nova categoria", "Nome da categoria:")
        if ok:
            self.ctx.study.create_category(name)
            self.toast("Categoria criada", "good")
