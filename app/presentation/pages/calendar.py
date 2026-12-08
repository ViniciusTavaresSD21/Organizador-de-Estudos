"""Calendário mensal e semanal com cores de meta diária e detalhe do dia."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ...domain.dates import (MONTHS_PT, WEEKDAYS_PT, WEEKDAYS_SHORT, add_months, fmt_date, fmt_hm, fmt_time, week_bounds)
from ...domain.models import DayGoalStatus
from .. import theme
from ..widgets.common import Card, PageHeader, badge, button, clear_layout, label
from .base import Page

STATUS_KIND = {DayGoalStatus.CUMPRIDA: "good", DayGoalStatus.NAO_CUMPRIDA: "bad", DayGoalStatus.EM_ANDAMENTO: "warn",
               DayGoalStatus.SEM_META: "neutral", DayGoalStatus.FUTURA: "neutral"}


def _rgba(hex_color: str, alpha: int) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


class CalendarPage(Page):
    KEY, TITLE = "calendario", "Calendário"
    TOPICS = ("study", "goals", "planning", "projects", "session", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        today = ctx.clock.today()
        self.year, self.month = today.year, today.month
        self.selected: date = today
        self.mode = "mes"
        self.body.addWidget(PageHeader("Calendário", "Verde: meta cumprida • Vermelho: meta não cumprida • Neutro: sem meta"))

        bar = Card()
        row = QHBoxLayout()
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Mensal", "mes")
        self.mode_combo.addItem("Semanal", "semana")
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        self.month_combo = QComboBox()
        for i, m in enumerate(MONTHS_PT, 1):
            self.month_combo.addItem(m, i)
        self.year_spin = QSpinBox()
        self.year_spin.setRange(1990, 2200)
        self.month_combo.currentIndexChanged.connect(self._nav_changed)
        self.year_spin.valueChanged.connect(self._nav_changed)
        self.title = label("", "h2")
        row.addWidget(self.mode_combo)
        row.addWidget(button("◀", "ghost", lambda: self.step(-1)))
        row.addWidget(self.month_combo)
        row.addWidget(self.year_spin)
        row.addWidget(button("▶", "ghost", lambda: self.step(1)))
        row.addWidget(button("Hoje", None, self.go_today))
        row.addStretch(1)
        row.addWidget(self.title)
        bar.lay.addLayout(row)
        self.body.addWidget(bar)

        main = QHBoxLayout()
        main.setSpacing(14)
        self.grid_card = Card()
        self.grid = QGridLayout()
        self.grid.setSpacing(6)
        self.grid_card.lay.addLayout(self.grid)
        main.addWidget(self.grid_card, 5)
        self.detail = Card("Detalhes do dia")
        self.detail_body = QVBoxLayout()
        self.detail_body.setSpacing(6)
        self.detail.lay.addLayout(self.detail_body)
        self.detail.lay.addStretch(1)
        main.addWidget(self.detail, 3)
        self.body.addLayout(main)
        self.body.addStretch(1)
        self._loading = False
        self.refresh()

    # --------------------------------------------------------------- navegação
    def _mode_changed(self) -> None:
        self.mode = self.mode_combo.currentData()
        self.refresh()

    def _nav_changed(self) -> None:
        if self._loading:
            return
        self.year, self.month = self.year_spin.value(), self.month_combo.currentData()
        if self.mode == "semana" or not (self.selected.year == self.year and self.selected.month == self.month):
            self.selected = date(self.year, self.month, min(self.selected.day, 28))
        self.refresh()

    def step(self, delta: int) -> None:
        if self.mode == "semana":
            self.selected = self.selected + timedelta(days=7 * delta)
            self.year, self.month = self.selected.year, self.selected.month
        else:
            self.year, self.month = add_months(self.year, self.month, delta)
            self.selected = date(self.year, self.month, min(self.selected.day, 28))
        self.refresh()

    def go_today(self) -> None:
        t = self.ctx.clock.today()
        self.year, self.month, self.selected = t.year, t.month, t
        self.refresh()

    def select(self, d: date) -> None:
        self.selected = d
        self.refresh()

    # ----------------------------------------------------------------- desenho
    def _cell_button(self, cell, in_month: bool = True) -> QPushButton:
        pal = theme.current()
        txt = f"{cell.day.day}"
        if cell.studied_seconds:
            txt += f"\n{fmt_hm(cell.studied_seconds)}"
        if cell.target_seconds is not None:
            txt += f"\nmeta {fmt_hm(cell.target_seconds)}" if not cell.studied_seconds else f" / {fmt_hm(cell.target_seconds)}"
        if cell.deadlines:
            txt += f"\n● {cell.deadlines} prazo(s)"
        b = QPushButton(txt)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setMinimumHeight(86 if self.mode == "mes" else 150)
        color = {DayGoalStatus.CUMPRIDA: _rgba(pal.good, 70), DayGoalStatus.NAO_CUMPRIDA: _rgba(pal.bad, 70),
                 DayGoalStatus.EM_ANDAMENTO: _rgba(pal.warn, 38)}.get(cell.status, pal.surface2)
        border = pal.accent if cell.day == self.selected else (pal.warn if cell.day == self.ctx.clock.today() else pal.border)
        width = 2 if cell.day in (self.selected, self.ctx.clock.today()) else 1
        b.setStyleSheet(f"QPushButton {{ background:{color}; border:{width}px solid {border}; border-radius:8px; "
                        f"text-align:left; padding:6px 8px; }} QPushButton:hover {{ border-color:{pal.accent}; }}")
        b.clicked.connect(lambda _=False, d=cell.day: self.select(d))
        return b

    def refresh(self) -> None:
        self._loading = True
        self.mode_combo.setCurrentIndex(0 if self.mode == "mes" else 1)
        self.month_combo.setCurrentIndex(self.month - 1)
        self.year_spin.setValue(self.year)
        self._loading = False
        clear_layout(self.grid)
        for i, w in enumerate(WEEKDAYS_SHORT):
            l = label(w, "muted")
            l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.grid.addWidget(l, 0, i)
        if self.mode == "mes":
            self.title.setText(f"{MONTHS_PT[self.month - 1]} de {self.year}")
            for r, week in enumerate(self.ctx.calendar.month_grid(self.year, self.month), 1):
                for c, cell in enumerate(week):
                    if cell is None:
                        self.grid.addWidget(QWidget(), r, c)
                    else:
                        self.grid.addWidget(self._cell_button(cell), r, c)
        else:
            s, e = week_bounds(self.selected)
            self.title.setText(f"Semana de {fmt_date(s)} a {fmt_date(e)}")
            for c, cell in enumerate(self.ctx.calendar.week(self.selected)):
                self.grid.addWidget(self._cell_button(cell), 1, c)
        for c in range(7):
            self.grid.setColumnStretch(c, 1)
        self._detail()

    def _detail(self) -> None:
        d = self.ctx.calendar.day_detail(self.selected)
        clear_layout(self.detail_body)
        self.detail_body.addWidget(label(f"{WEEKDAYS_PT[d.day.weekday()]}, {fmt_date(d.day)}", "h2"))
        row = QHBoxLayout()
        row.addWidget(badge(d.status.label, STATUS_KIND[d.status]))
        row.addStretch(1)
        w = QWidget()
        w.setLayout(row)
        self.detail_body.addWidget(w)
        self.detail_body.addWidget(label(f"Tempo estudado: {fmt_hm(d.studied_seconds)}"))
        self.detail_body.addWidget(label("Meta diária: " + ("sem meta" if d.target_seconds is None else fmt_hm(d.target_seconds))))
        if d.target_seconds is not None:
            diff = d.studied_seconds - d.target_seconds
            self.detail_body.addWidget(label(("Excedente: " if diff >= 0 else "Faltaram: ") + fmt_hm(abs(diff)), "muted"))

        self.detail_body.addWidget(label("Estudos realizados", "h2"))
        if not d.entries:
            self.detail_body.addWidget(label("Nenhum estudo neste dia.", "muted"))
        for e in d.entries:
            extra = " • ".join(x for x in (e.category_name, e.project_name, e.discipline_name) if x)
            self.detail_body.addWidget(label(f"{fmt_time(e.started_at)} — {e.title}  ({fmt_hm(e.duration_seconds)})", wrap=True))
            self.detail_body.addWidget(label(extra, "muted", wrap=True))
        if d.objectives or d.projects or d.requirements:
            self.detail_body.addWidget(label("Prazos neste dia", "h2"))
        for o, theme_name, outcome in d.objectives:
            self.detail_body.addWidget(label(f"Objetivo: {o.title} — {outcome.label}", wrap=True))
        for p in d.projects:
            self.detail_body.addWidget(label(f"Projeto: {p.name} — {p.status.label}", wrap=True))
        for r in d.requirements:
            self.detail_body.addWidget(label(f"Requisito: {r.title} — {r.status.label}", wrap=True))
