"""Histórico de estudos: consultas por período, categoria, projeto e disciplina. Sem exclusão."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel

from ...domain.dates import (MONTHS_PT, add_months, fmt_clock, fmt_date, fmt_datetime, fmt_hm, period_bounds)
from ..widgets.charts import HBarChart
from ..widgets.common import (BaseDialog, Card, PageHeader, button, date_edit, guarded, label, to_date, to_qdate)
from .base import Page, fill_table, make_table, selected_id
from .study import EntryForm

KINDS = [("Dia", "dia"), ("Semana", "semana"), ("Mês", "mes"), ("Ano", "ano"), ("Tudo", "tudo")]


class EditEntryDialog(BaseDialog):
    def __init__(self, ctx, parent, entry):
        super().__init__(parent, "Editar registro de estudo", min_width=540)
        self.ctx, self.entry = ctx, entry
        self.body.addWidget(label(
            f"Horário: {fmt_datetime(entry.started_at)} → {fmt_datetime(entry.ended_at)}   •   "
            f"Duração: {fmt_clock(entry.duration_seconds)}", "muted", wrap=True))
        self.body.addWidget(label("Horário e duração são calculados pelo cronômetro e não podem ser alterados.",
                                  "muted", wrap=True))
        self.form = EntryForm(ctx, entry)
        self.body.addWidget(self.form)

    def validate(self) -> None:
        self.ctx.study.update_entry(self.entry.id, self.form.values())


class HistoryPage(Page):
    KEY, TITLE = "historico", "Histórico"
    TOPICS = ("study", "projects", "academic", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        self.ref = ctx.clock.today()
        self.body.addWidget(PageHeader("Histórico", "Consulte os estudos registrados (registros antigos não são excluídos)"))

        f = Card()
        r1 = QHBoxLayout()
        self.kind = QComboBox()
        for text, key in KINDS:
            self.kind.addItem(text, key)
        self.kind.setCurrentIndex(2)
        self.prev_btn = button("◀", "ghost", lambda: self.shift(-1))
        self.next_btn = button("▶", "ghost", lambda: self.shift(1))
        self.today_btn = button("Hoje", None, self.go_today)
        self.date = date_edit(self.ref)
        self.period_label = label("", "h2")
        for w in (label("Período:"), self.kind, self.prev_btn, self.date, self.next_btn, self.today_btn):
            r1.addWidget(w)
        r1.addStretch(1)
        r1.addWidget(self.period_label)
        f.lay.addLayout(r1)
        r2 = QHBoxLayout()
        self.cat = QComboBox()
        self.proj = QComboBox()
        self.disc = QComboBox()
        for lab, w in (("Categoria", self.cat), ("Projeto", self.proj), ("Disciplina", self.disc)):
            r2.addWidget(label(lab))
            r2.addWidget(w, 1)
        r2.addWidget(button("Limpar filtros", "ghost", self.clear_filters))
        f.lay.addLayout(r2)
        self.body.addWidget(f)

        self.kind.currentIndexChanged.connect(self._changed)
        self.date.dateChanged.connect(self._changed)
        for c in (self.cat, self.proj, self.disc):
            c.currentIndexChanged.connect(self._changed)

        self.summary = label("", "h2")
        self.body.addWidget(self.summary)
        self.table = make_table(["Data", "Início", "Título", "Categoria", "Projeto", "Disciplina", "Duração"], stretch=2,
                                min_height=300)
        self.table.doubleClicked.connect(lambda _: self.on_edit())
        self.body.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(button("Editar informações", "primary", self.on_edit))
        row.addWidget(label("Duplo clique também edita. Apenas textos e vínculos são editáveis.", "muted"))
        row.addStretch(1)
        self.body.addLayout(row)

        self.chart_card = Card("Tempo por categoria no período")
        self.chart = HBarChart(fmt=lambda v: fmt_hm(v))
        self.chart_card.add(self.chart)
        self.body.addWidget(self.chart_card)
        self._loading = False
        self._reload_filters()
        self.refresh()

    def _reload_filters(self) -> None:
        self._loading = True
        cur = (self.cat.currentData(), self.proj.currentData(), self.disc.currentData())
        self.cat.clear(); self.proj.clear(); self.disc.clear()
        self.cat.addItem("Todas", None); self.proj.addItem("Todos", None); self.disc.addItem("Todas", None)
        for c in self.ctx.study.list_categories():
            self.cat.addItem(c.name, c.id)
        for p in self.ctx.projects.list_projects():
            self.proj.addItem(p.name, p.id)
        for d in self.ctx.academic.list_disciplines():
            self.disc.addItem(d.name, d.id)
        for combo, v in zip((self.cat, self.proj, self.disc), cur):
            for i in range(combo.count()):
                if combo.itemData(i) == v:
                    combo.setCurrentIndex(i)
        self._loading = False

    def _changed(self) -> None:
        if self._loading:
            return
        self.ref = to_date(self.date.date())
        self.refresh(reload_filters=False)

    def shift(self, step: int) -> None:
        kind = self.kind.currentData()
        d = self.ref
        if kind == "dia":
            d += timedelta(days=step)
        elif kind == "semana":
            d += timedelta(days=7 * step)
        elif kind == "mes":
            y, m = add_months(d.year, d.month, step)
            d = date(y, m, min(d.day, 28))
        elif kind == "ano":
            d = date(d.year + step, min(d.month, 12), min(d.day, 28))
        self.date.setDate(to_qdate(d))

    def go_today(self) -> None:
        self.date.setDate(to_qdate(self.ctx.clock.today()))

    def clear_filters(self) -> None:
        for c in (self.cat, self.proj, self.disc):
            c.setCurrentIndex(0)

    def refresh(self, reload_filters: bool = True) -> None:
        if reload_filters:
            self._reload_filters()
        kind = self.kind.currentData()
        for w in (self.prev_btn, self.next_btn, self.date):
            w.setEnabled(kind != "tudo")
        res = self.ctx.study.history(kind, self.ref, category_id=self.cat.currentData(),
                                     project_id=self.proj.currentData(), discipline_id=self.disc.currentData())
        if kind == "tudo":
            self.period_label.setText("Todo o período")
        elif res.start == res.end:
            self.period_label.setText(fmt_date(res.start))
        else:
            self.period_label.setText(f"{fmt_date(res.start)} a {fmt_date(res.end)}")
        self.summary.setText(f"{len(res.entries)} registro(s) • {fmt_hm(res.total_seconds)} estudados")
        fill_table(self.table, [[fmt_date(e.study_date), e.started_at.strftime("%H:%M"), e.title, e.category_name,
                                 e.project_name or "—", e.discipline_name or "—", fmt_hm(e.duration_seconds)]
                                for e in res.entries], ids=[e.id for e in res.entries])
        totals: dict[str, int] = {}
        for e in res.entries:
            totals[e.category_name] = totals.get(e.category_name, 0) + e.duration_seconds
        self.chart.set_data(sorted(totals.items(), key=lambda kv: -kv[1]), animate=False)

    @guarded
    def on_edit(self) -> None:
        eid = selected_id(self.table)
        if eid is None:
            self.toast("Selecione um registro para editar", "warn")
            return
        entry = self.ctx.study.get_entry(eid)
        if EditEntryDialog(self.ctx, self, entry).exec():
            self.toast("Registro atualizado", "good")
