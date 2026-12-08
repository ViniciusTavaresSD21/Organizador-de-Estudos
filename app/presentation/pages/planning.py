"""Planejamento semanal: objetivos com peso, prazo e modos flexível/obrigatório."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLineEdit, QTextEdit,
                               QVBoxLayout)

from ...domain import planning as rules
from ...domain.dates import fmt_date, fmt_datetime, fmt_percent
from ...domain.models import ObjectiveOutcome, PlanMode, PlanStatus
from .. import theme
from ..widgets.charts import HBarChart
from ..widgets.common import (AnimatedBar, BaseDialog, Card, PageHeader, StatTile, badge, button, confirm, date_edit,
                              guarded, label, to_date, to_qdate)
from .base import Page, fill_table, make_table, selected_id

OUTCOME_COLOR = {ObjectiveOutcome.CONCLUIDO_NO_PRAZO: "good", ObjectiveOutcome.CONCLUIDO_ATRASADO: "warn",
                 ObjectiveOutcome.NAO_REALIZADO: "bad", ObjectiveOutcome.PENDENTE: "info"}


class PlanDialog(BaseDialog):
    def __init__(self, ctx, parent, plan=None):
        super().__init__(parent, "Editar planejamento" if plan else "Novo planejamento semanal")
        self.ctx, self.plan = ctx, plan
        form = QFormLayout()
        self.theme_edit = QLineEdit(plan.theme if plan else "")
        self.desc = QTextEdit(plan.description if plan else "")
        self.desc.setFixedHeight(76)
        today = ctx.clock.today()
        self.start = date_edit(plan.start_date if plan else today)
        self.end = date_edit(plan.end_date if plan else today + timedelta(days=6))
        self.mode = QComboBox()
        self.mode.addItem("Flexível — permite criar objetivos mesmo com pendências", PlanMode.FLEXIVEL)
        self.mode.addItem("Obrigatório — um objetivo obrigatório bloqueia a criação de novos", PlanMode.OBRIGATORIO)
        form.addRow("Tema *", self.theme_edit)
        form.addRow("Descrição", self.desc)
        form.addRow("Data inicial *", self.start)
        form.addRow("Data final *", self.end)
        if plan is None:
            form.addRow("Modo de cobrança", self.mode)
        self.body.addLayout(form)
        self.body.addWidget(label("As datas são livres: o planejamento não precisa começar na segunda-feira.", "muted", wrap=True))

    def validate(self) -> None:
        s, e = to_date(self.start.date()), to_date(self.end.date())
        if self.plan:
            self.ctx.planning.update_plan(self.plan.id, self.theme_edit.text(), self.desc.toPlainText(), s, e)
        else:
            self.ctx.planning.create_plan(self.theme_edit.text(), self.desc.toPlainText(), s, e, self.mode.currentData())


class ObjectiveDialog(BaseDialog):
    def __init__(self, ctx, parent, plan, objective=None, remaining: float = 100.0):
        super().__init__(parent, "Editar objetivo" if objective else "Novo objetivo")
        self.ctx, self.plan, self.obj = ctx, plan, objective
        form = QFormLayout()
        self.title = QLineEdit(objective.title if objective else "")
        self.desc = QTextEdit(objective.description if objective else "")
        self.desc.setFixedHeight(76)
        self.weight = QDoubleSpinBox()
        self.weight.setRange(0.01, 100)
        self.weight.setDecimals(2)
        self.weight.setSuffix(" %")
        self.weight.setValue(objective.weight if objective else max(0.01, min(remaining, 100)))
        today = ctx.clock.today()
        default_deadline = objective.deadline if objective else max(today, plan.start_date)
        self.deadline = date_edit(default_deadline)
        self.deadline.setMinimumDate(to_qdate(min(plan.start_date, default_deadline)))
        self.deadline.setMaximumDate(to_qdate(plan.end_date))
        self.mandatory = QCheckBox("Objetivo obrigatório (bloqueia a criação de novos objetivos até ser concluído)")
        self.mandatory.setVisible(plan.mode == PlanMode.OBRIGATORIO and objective is None)
        form.addRow("Título *", self.title)
        form.addRow("Descrição", self.desc)
        form.addRow("Peso *", self.weight)
        form.addRow("Prazo *", self.deadline)
        self.body.addLayout(form)
        self.body.addWidget(self.mandatory)
        self.body.addWidget(label(f"Disponível para pesos: {remaining:.2f}%. A soma deve chegar a 100% para finalizar.",
                                  "muted", wrap=True))

    def validate(self) -> None:
        d = to_date(self.deadline.date())
        if self.obj:
            self.ctx.planning.update_objective(self.obj.id, self.title.text(), self.desc.toPlainText(),
                                               self.weight.value(), d)
        else:
            self.ctx.planning.create_objective(self.plan.id, self.title.text(), self.desc.toPlainText(),
                                               self.weight.value(), d, self.mandatory.isChecked())


class PlanningPage(Page):
    KEY, TITLE = "planejamento", "Planejamento"
    TOPICS = ("planning", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        self.plan_id: Optional[int] = None
        self.head = PageHeader("Planejamento semanal", "Objetivos binários (concluído ou pendente) com peso e prazo")
        self.body.addWidget(self.head)
        self.head.add_action(button("+ Novo planejamento", "primary", self.on_new_plan))

        sel = QHBoxLayout()
        sel.addWidget(label("Exibindo:"))
        self.plan_combo = QComboBox()
        self.plan_combo.currentIndexChanged.connect(self._plan_selected)
        sel.addWidget(self.plan_combo, 1)
        self.body.addLayout(sel)

        self.info = Card()
        self.i_title = label("", "h2")
        self.i_meta = label("", "muted", wrap=True)
        self.i_badges = QHBoxLayout()
        self.i_mode = badge("", "info")
        self.i_status = badge("", "good")
        self.i_badges.addWidget(self.i_mode)
        self.i_badges.addWidget(self.i_status)
        self.i_badges.addStretch(1)
        self.i_weights = label("", "muted")
        self.i_bar = AnimatedBar(self, 10)
        self.i_block = label("", wrap=True)
        for x in (self.i_title, self.i_meta):
            self.info.add(x)
        self.info.lay.addLayout(self.i_badges)
        for x in (self.i_weights, self.i_bar, self.i_block):
            self.info.add(x)
        self.body.addWidget(self.info)

        tools = QHBoxLayout()
        self.b_new = button("+ Novo objetivo", "primary", self.on_new_objective)
        self.b_edit_plan = button("Editar planejamento", None, self.on_edit_plan)
        self.b_final = button("Finalizar planejamento", None, self.on_finalize)
        self.b_del_plan = button("Excluir planejamento vazio", "ghost", self.on_delete_plan)
        for b in (self.b_new, self.b_edit_plan, self.b_final, self.b_del_plan):
            tools.addWidget(b)
        tools.addStretch(1)
        self.body.addLayout(tools)

        self.table = make_table(["Objetivo", "Peso", "Prazo", "Obrigatório", "Situação", "Concluído em"], stretch=0,
                                min_height=220)
        self.table.doubleClicked.connect(lambda _: self.on_edit_objective())
        self.body.addWidget(self.table)
        row = QHBoxLayout()
        self.b_done = button("✓ Concluir objetivo", "primary", self.on_complete)
        self.b_edit = button("Editar", None, self.on_edit_objective)
        self.b_del = button("Excluir", "danger", self.on_delete_objective)
        for b in (self.b_done, self.b_edit, self.b_del):
            row.addWidget(b)
        row.addWidget(label("Concluir nunca é bloqueado pelo modo obrigatório.", "muted"))
        row.addStretch(1)
        self.body.addLayout(row)

        tiles = QHBoxLayout()
        self.s_done = StatTile("Concluídos")
        self.s_late = StatTile("Concluídos com atraso")
        self.s_not = StatTile("Não realizados")
        self.s_pct = StatTile("Cumprimento (ponderado)")
        self.s_punct = StatTile("Pontualidade")
        for t in (self.s_done, self.s_late, self.s_not, self.s_pct, self.s_punct):
            tiles.addWidget(t)
        self.body.addLayout(tiles)
        self.chart_card = Card("Objetivos por situação")
        self.chart = HBarChart(fmt=lambda v: f"{v:.0f}")
        self.chart_card.add(self.chart)
        self.body.addWidget(self.chart_card)
        self.body.addStretch(1)
        self._loading = False
        self.refresh()

    # ------------------------------------------------------------------ dados
    def refresh(self) -> None:
        pal = theme.current()
        plans = self.ctx.planning.list_plans()
        self._loading = True
        self.plan_combo.clear()
        for p in plans:
            self.plan_combo.addItem(f"{'● ' if p.status == PlanStatus.ATIVO else ''}{p.theme}  ({fmt_date(p.start_date)} a {fmt_date(p.end_date)})"
                                    f" — {p.status.label}", p.id)
        ids = [p.id for p in plans]
        active = self.ctx.planning.active_plan()
        active_id = active.id if active else None
        if self.plan_id not in ids or (active_id is not None and active_id != getattr(self, "_last_active", None)):
            self.plan_id = active_id if active_id is not None else (ids[0] if ids else None)
        self._last_active = active_id
        if self.plan_id in ids:
            self.plan_combo.setCurrentIndex(ids.index(self.plan_id))
        self._loading = False
        self.plan_combo.setEnabled(bool(plans))
        has_active = self.ctx.planning.active_plan() is not None
        self.head.subtitle.setText("Objetivos binários (concluído ou pendente) com peso e prazo" if has_active else
                                   "Nenhum planejamento ativo — crie um novo para começar")
        if self.plan_id is None:
            self.info.hide()
            for b in (self.b_new, self.b_edit_plan, self.b_final, self.b_del_plan, self.b_done, self.b_edit, self.b_del):
                b.setEnabled(False)
            fill_table(self.table, [])
            for t in (self.s_done, self.s_late, self.s_not, self.s_pct, self.s_punct):
                t.set("—")
            self.chart.set_data([])
            return
        self.info.show()
        plan = self.ctx.planning.get_plan(self.plan_id)
        active = plan.status == PlanStatus.ATIVO
        objs = self.ctx.planning.objectives(plan.id)
        today = self.ctx.clock.today()
        total = rules.weights_sum(objs)
        self.i_title.setText(plan.theme)
        self.i_meta.setText(f"{fmt_date(plan.start_date)} a {fmt_date(plan.end_date)}" +
                            (f" • finalizado em {fmt_datetime(plan.finalized_at)}" if plan.finalized_at else "") +
                            (f"\n{plan.description}" if plan.description else ""))
        self.i_mode.setText(f"Modo {plan.mode.label.lower()}")
        self.i_status.setText(plan.status.label)
        self.i_status.setProperty("badge", "good" if active else "neutral")
        from ..widgets.common import repolish
        repolish(self.i_status)
        ok = abs(total - 100) <= rules.WEIGHT_TOLERANCE
        self.i_weights.setText(f"Soma dos pesos: {total:.2f}% de 100%" + (" ✓" if ok else " — precisa chegar a 100% para finalizar"))
        self.i_bar.set_value(total, pal.good if ok else (pal.bad if total > 100 else pal.warn))
        can, why = self.ctx.planning.can_create_objective(plan.id)
        blocker = self.ctx.planning.mandatory_blocker(plan.id)
        self.i_block.setText(("🔒 Criação de novos objetivos bloqueada: " + why +
                              "  Os objetivos já existentes continuam acessíveis e podem ser concluídos.") if blocker else "")
        self.i_block.setVisible(bool(blocker))
        self.b_new.setEnabled(can)
        self.b_new.setToolTip("" if can else why)
        for b in (self.b_edit_plan, self.b_final, self.b_done, self.b_edit, self.b_del):
            b.setEnabled(active)
        self.b_del_plan.setEnabled(active and not objs)

        rows, ids2, colors = [], [], []
        for o in objs:
            oc = rules.outcome(o, today)
            rows.append([o.title, f"{o.weight:g}%", fmt_date(o.deadline), "Sim" if o.is_mandatory else "Não",
                         oc.label, fmt_datetime(o.completed_at) if o.completed_at else "—"])
            ids2.append(o.id)
            colors.append({"good": pal.good, "warn": pal.warn, "bad": pal.bad}.get(OUTCOME_COLOR[oc]))
        fill_table(self.table, rows, ids2, colors)
        st = rules.plan_stats(objs, today)
        self.s_done.set(f"{st.completed}/{st.total}", f"{st.on_time} no prazo")
        self.s_late.set(str(st.late), "concluídos depois do prazo")
        self.s_not.set(str(st.not_done), "encerrados sem conclusão")
        self.s_pct.set(fmt_percent(st.completion_percent), "soma dos pesos concluídos", st.completion_percent)
        self.s_punct.set(fmt_percent(st.punctuality_percent), "concluídos no prazo (por peso)" if st.punctuality_percent is not None else "nenhum concluído ainda",
                         st.punctuality_percent)
        self.chart.set_data([("Concluídos no prazo", st.on_time, pal.good), ("Concluídos com atraso", st.late, pal.warn),
                             ("Não realizados", st.not_done, pal.bad), ("Pendentes", st.pending, pal.info)],
                            max_value=max(1, st.total), animate=False)

    def _plan_selected(self) -> None:
        if not self._loading:
            self.plan_id = self.plan_combo.currentData()
            self.refresh()

    def _plan(self):
        return self.ctx.planning.get_plan(self.plan_id)

    # ------------------------------------------------------------------ ações
    @guarded
    def on_new_plan(self) -> None:
        if PlanDialog(self.ctx, self).exec():
            self.plan_id = self.ctx.planning.active_plan().id
            self.toast("Planejamento criado")

    @guarded
    def on_edit_plan(self) -> None:
        if PlanDialog(self.ctx, self, self._plan()).exec():
            self.toast("Planejamento atualizado")

    @guarded
    def on_finalize(self) -> None:
        plan = self._plan()
        self.ctx.planning.expire_overdue()
        rules.validate_weights_sum(self.ctx.planning.objectives(plan.id))
        if confirm(self, "Finalizar planejamento",
                   f"Finalizar “{plan.theme}”? Objetivos pendentes serão encerrados como pendentes e prejudicam a avaliação. "
                   "Um planejamento finalizado não pode ser reaberto.", "Finalizar"):
            self.ctx.planning.finalize_plan(plan.id)
            self.toast("Planejamento finalizado")

    @guarded
    def on_delete_plan(self) -> None:
        if confirm(self, "Excluir planejamento", "Excluir este planejamento (sem objetivos)?", "Excluir", danger=True):
            self.ctx.planning.delete_plan(self.plan_id)
            self.plan_id = None
            self.toast("Planejamento excluído", "warn")

    @guarded
    def on_new_objective(self) -> None:
        plan = self._plan()
        remaining = max(0.0, 100 - self.ctx.planning.weights_total(plan.id))
        if ObjectiveDialog(self.ctx, self, plan, None, remaining).exec():
            self.toast("Objetivo criado")

    def _sel_objective(self):
        oid = selected_id(self.table)
        if oid is None:
            self.toast("Selecione um objetivo", "warn")
            return None
        return self.ctx.planning.get_objective(oid)

    @guarded
    def on_edit_objective(self) -> None:
        o = self._sel_objective()
        if o is None:
            return
        plan = self._plan()
        if plan.status != PlanStatus.ATIVO:
            return self.toast("Planejamento finalizado: somente leitura", "warn")
        remaining = max(0.0, 100 - self.ctx.planning.weights_total(plan.id) + o.weight)
        if ObjectiveDialog(self.ctx, self, plan, o, remaining).exec():
            self.toast("Objetivo atualizado")

    @guarded
    def on_complete(self) -> None:
        o = self._sel_objective()
        if o is None:
            return
        late = self.ctx.clock.today() > o.deadline
        if confirm(self, "Concluir objetivo",
                   f"Marcar “{o.title}” como concluído?" + ("\nO prazo já venceu: o atraso ficará registrado." if late else ""),
                   "Concluir"):
            self.ctx.planning.complete_objective(o.id)
            self.toast("Objetivo concluído" + (" (com atraso)" if late else ""), "warn" if late else "good")

    @guarded
    def on_delete_objective(self) -> None:
        o = self._sel_objective()
        if o and confirm(self, "Excluir objetivo", f"Excluir “{o.title}”?", "Excluir", danger=True):
            self.ctx.planning.delete_objective(o.id)
            self.toast("Objetivo excluído", "warn")
