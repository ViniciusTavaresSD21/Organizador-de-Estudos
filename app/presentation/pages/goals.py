"""Metas diárias (recorrentes e excepcionais) e mensais. Metas não são editáveis: concluir ou excluir."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

from ...domain.dates import MONTHS_PT, WEEKDAYS_PT, fmt_date, fmt_hm, fmt_percent
from ...domain.models import GoalKind, GoalStatus
from .. import theme
from ..widgets.common import (AnimatedBar, BaseDialog, Card, DurationEdit, PageHeader, badge, button, confirm,
                              date_edit, guarded, label, to_date)
from .base import Page, fill_table, make_table, selected_id


class RecurringDialog(BaseDialog):
    def __init__(self, ctx, parent):
        super().__init__(parent, "Nova meta diária recorrente", ok_text="Criar meta")
        self.ctx = ctx
        self.body.addWidget(label("Dias da semana:"))
        row = QHBoxLayout()
        self.checks = []
        for i, name in enumerate(WEEKDAYS_PT):
            c = QCheckBox(name[:3])
            self.checks.append(c)
            row.addWidget(c)
        self.body.addLayout(row)
        form = QFormLayout()
        self.dur = DurationEdit(120)
        self.start = date_edit(ctx.clock.today())
        form.addRow("Meta por dia", self.dur)
        form.addRow("Vale a partir de", self.start)
        self.body.addLayout(form)
        self.body.addWidget(label("Depois de criada, a meta não pode ser editada: só concluída ou excluída.", "muted", wrap=True))

    def validate(self) -> None:
        days = [i for i, c in enumerate(self.checks) if c.isChecked()]
        self.ctx.goals.create_recurring(days, self.dur.minutes(), to_date(self.start.date()))


class ExceptionDialog(BaseDialog):
    def __init__(self, ctx, parent):
        super().__init__(parent, "Nova meta excepcional", ok_text="Criar meta")
        self.ctx = ctx
        form = QFormLayout()
        self.day = date_edit(ctx.clock.today())
        self.dur = DurationEdit(240)
        form.addRow("Data", self.day)
        form.addRow("Meta do dia", self.dur)
        self.body.addLayout(form)
        self.body.addWidget(label("A meta excepcional vale somente para essa data e sobrepõe a recorrente.", "muted", wrap=True))

    def validate(self) -> None:
        self.ctx.goals.create_exception(to_date(self.day.date()), self.dur.minutes())


class MonthlyDialog(BaseDialog):
    def __init__(self, ctx, parent):
        super().__init__(parent, "Nova meta mensal", ok_text="Criar meta")
        self.ctx = ctx
        today = ctx.clock.today()
        form = QFormLayout()
        self.month = QComboBox()
        for i, m in enumerate(MONTHS_PT, 1):
            self.month.addItem(m, i)
        self.month.setCurrentIndex(today.month - 1)
        self.year = QSpinBox()
        self.year.setRange(today.year, today.year + 10)
        self.year.setValue(today.year)
        self.hours = QSpinBox()
        self.hours.setRange(1, 744)
        self.hours.setValue(30)
        self.hours.setSuffix(" horas")
        form.addRow("Mês", self.month)
        form.addRow("Ano", self.year)
        form.addRow("Meta de tempo total", self.hours)
        self.body.addLayout(form)
        self.body.addWidget(label("A meta mensal é independente das metas diárias e não pode ser editada depois.", "muted", wrap=True))

    def validate(self) -> None:
        self.ctx.goals.create_monthly(self.year.value(), self.month.currentData(), self.hours.value() * 60)


class GoalsPage(Page):
    KEY, TITLE = "metas", "Metas"
    TOPICS = ("goals", "study", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        self.body.addWidget(PageHeader("Metas", "Metas diárias por dia da semana, exceções por data e meta mensal"))
        tabs = QTabWidget()
        tabs.addTab(self._daily_tab(), "Metas diárias")
        tabs.addTab(self._monthly_tab(), "Metas mensais")
        self.body.addWidget(tabs, 1)
        self.refresh()

    # ----------------------------------------------------------------- diárias
    def _daily_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.addWidget(label("Cada dia é avaliado isoladamente: uma meta não cumprida não é compensada em outro dia.", "muted", wrap=True))
        self.week_grid = QGridLayout()
        lay.addLayout(self.week_grid)
        row = QHBoxLayout()
        row.addWidget(button("+ Meta recorrente", "primary", self.on_new_recurring))
        row.addWidget(button("+ Meta excepcional (data)", None, self.on_new_exception))
        row.addStretch(1)
        lay.addLayout(row)
        self.dtable = make_table(["Tipo", "Quando", "Meta", "Situação", "Criada em"], stretch=1, min_height=240)
        lay.addWidget(self.dtable, 1)
        row2 = QHBoxLayout()
        row2.addWidget(button("Concluir meta", None, self.on_complete_daily))
        row2.addWidget(button("Excluir meta", "danger", self.on_delete_daily))
        row2.addWidget(label("Para corrigir uma meta, exclua-a e cadastre outra.", "muted"))
        row2.addStretch(1)
        lay.addLayout(row2)
        return w

    # ----------------------------------------------------------------- mensais
    def _monthly_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        self.cur_card = Card("Mês atual")
        self.cur_text = label("", wrap=True)
        self.cur_bar = AnimatedBar(self, 14)
        self.cur_detail = label("", "muted", wrap=True)
        for x in (self.cur_text, self.cur_bar, self.cur_detail):
            self.cur_card.add(x)
        lay.addWidget(self.cur_card)
        row = QHBoxLayout()
        row.addWidget(button("+ Meta mensal", "primary", self.on_new_monthly))
        row.addStretch(1)
        lay.addLayout(row)
        self.mtable = make_table(["Mês", "Meta", "Estudado", "Percentual", "Situação"], stretch=0, min_height=240)
        lay.addWidget(self.mtable, 1)
        row2 = QHBoxLayout()
        row2.addWidget(button("Concluir meta", None, self.on_complete_monthly))
        row2.addWidget(button("Excluir meta", "danger", self.on_delete_monthly))
        row2.addStretch(1)
        lay.addLayout(row2)
        return w

    # ------------------------------------------------------------------ dados
    def refresh(self) -> None:
        pal = theme.current()
        today = self.ctx.clock.today()
        # resumo semanal da meta vigente
        while self.week_grid.count():
            it = self.week_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for i, name in enumerate(WEEKDAYS_PT):
            # próxima data desse dia da semana a partir de hoje
            d = today + timedelta(days=(i - today.weekday()) % 7)
            tgt = self.ctx.goals.target_seconds_for(d)
            tile = Card(name, flat=True)
            tile.add(label("sem meta" if tgt is None else fmt_hm(tgt), "big" if tgt else "muted"))
            self.week_grid.addWidget(tile, 0, i)
        goals = self.ctx.goals.list_daily()
        rows, ids = [], []
        for g in goals:
            if g.kind == GoalKind.RECORRENTE:
                when = f"Toda {WEEKDAYS_PT[g.weekday].lower()}" + f" desde {fmt_date(g.start_date)}" + \
                       (f" até {fmt_date(g.end_date)}" if g.end_date else "")
            else:
                when = fmt_date(g.goal_date)
            rows.append([g.kind.label, when, fmt_hm(g.target_seconds), g.status.label, fmt_date(g.created_at.date())])
            ids.append(g.id)
        fill_table(self.dtable, rows, ids)
        # mensais
        prog = self.ctx.goals.monthly_progress(today.year, today.month)
        if prog is None:
            self.cur_text.setText(f"{MONTHS_PT[today.month - 1]} de {today.year}: nenhuma meta mensal cadastrada.")
            self.cur_bar.set_value(0)
            self.cur_detail.setText("")
        else:
            self.cur_text.setText(f"{MONTHS_PT[today.month - 1]} de {today.year}: {fmt_hm(prog.studied_seconds)} de "
                                  f"{fmt_hm(prog.target_seconds)} ({fmt_percent(prog.percent)})")
            self.cur_bar.set_value(prog.percent_capped, pal.good if prog.completed else None)
            need = "—" if prog.required_daily_seconds is None else fmt_hm(prog.required_daily_seconds)
            self.cur_detail.setText(f"Restante: {fmt_hm(prog.remaining_seconds)} • {prog.days_left} dia(s) restantes • "
                                    f"média diária necessária: {need}")
        mrows, mids = [], []
        for g in self.ctx.goals.list_monthly():
            p = self.ctx.goals.monthly_progress(g.year, g.month)
            mrows.append([f"{MONTHS_PT[g.month - 1]}/{g.year}", fmt_hm(g.target_seconds), fmt_hm(p.studied_seconds),
                          fmt_percent(p.percent), g.status.label + (" • atingida" if p.completed else "")])
            mids.append(g.id)
        fill_table(self.mtable, mrows, mids)

    # ------------------------------------------------------------------ ações
    @guarded
    def on_new_recurring(self) -> None:
        if RecurringDialog(self.ctx, self).exec():
            self.toast("Meta recorrente criada")

    @guarded
    def on_new_exception(self) -> None:
        if ExceptionDialog(self.ctx, self).exec():
            self.toast("Meta excepcional criada")

    @guarded
    def on_complete_daily(self) -> None:
        gid = selected_id(self.dtable)
        if gid is None:
            return self.toast("Selecione uma meta", "warn")
        if confirm(self, "Concluir meta", "Concluir esta meta? Ela deixa de valer a partir de hoje.", "Concluir"):
            self.ctx.goals.complete_daily(gid)
            self.toast("Meta concluída")

    @guarded
    def on_delete_daily(self) -> None:
        gid = selected_id(self.dtable)
        if gid is None:
            return self.toast("Selecione uma meta", "warn")
        if confirm(self, "Excluir meta", "Excluir esta meta? O calendário e a avaliação em andamento serão recalculados "
                                         "(avaliações já encerradas não mudam).", "Excluir", danger=True):
            self.ctx.goals.delete_daily(gid)
            self.toast("Meta excluída", "warn")

    @guarded
    def on_new_monthly(self) -> None:
        if MonthlyDialog(self.ctx, self).exec():
            self.toast("Meta mensal criada")

    @guarded
    def on_complete_monthly(self) -> None:
        gid = selected_id(self.mtable)
        if gid is None:
            return self.toast("Selecione uma meta", "warn")
        self.ctx.goals.complete_monthly(gid)
        self.toast("Meta mensal concluída")

    @guarded
    def on_delete_monthly(self) -> None:
        gid = selected_id(self.mtable)
        if gid is None:
            return self.toast("Selecione uma meta", "warn")
        if confirm(self, "Excluir meta mensal", "Excluir esta meta mensal?", "Excluir", danger=True):
            self.ctx.goals.delete_monthly(gid)
            self.toast("Meta mensal excluída", "warn")
