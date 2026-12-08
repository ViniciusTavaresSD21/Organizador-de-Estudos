"""Avaliação mensal (0–100) e índice anual."""
from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QSpinBox, QVBoxLayout

from ...domain import evaluation as ev
from ...domain.dates import MONTHS_PT, MONTHS_SHORT, fmt_date, fmt_datetime, month_bounds
from ...domain.errors import DomainError
from .. import theme
from ..widgets.charts import BarChart, LineChart, RingGauge
from ..widgets.common import (Card, PageHeader, StatTile, badge, button, clear_layout, confirm, guarded, label,
                              repolish)
from .base import Page, fill_table, make_table

CLASS_KIND = {"Excelente": "good", "Bom": "info", "Atenção": "warn", "Ruim": "bad"}


def _score_color(score):
    pal = theme.current()
    return pal.good if score >= 75 else (pal.warn if score >= 50 else pal.bad)


def _dates_text(values, limit=12) -> str:
    ds = [date.fromisoformat(v).strftime("%d/%m") for v in values]
    return ", ".join(ds[:limit]) + (f" … (+{len(ds) - limit})" if len(ds) > limit else "") if ds else "—"


class EvaluationsPage(Page):
    KEY, TITLE = "avaliacoes", "Avaliações"
    TOPICS = ("evaluation", "study", "goals", "planning", "settings", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        today = ctx.clock.today()
        self.body.addWidget(PageHeader("Avaliações mensais", "Nota de 0 a 100 baseada somente em estudos e planejamento"))
        bar = Card()
        row = QHBoxLayout()
        self.month = QComboBox()
        for i, m in enumerate(MONTHS_PT, 1):
            self.month.addItem(m, i)
        self.month.setCurrentIndex(today.month - 1)
        self.year = QSpinBox()
        self.year.setRange(2000, 2200)
        self.year.setValue(today.year)
        self.month.currentIndexChanged.connect(self.refresh)
        self.year.valueChanged.connect(self.refresh)
        self.state_badge = badge("", "info")
        self.b_close = button("Encerrar avaliação do mês", "primary", self.on_close)
        self.b_weights = button("Configurar pesos…", "ghost", lambda: self.host.navigate("configuracoes"))
        for w in (label("Mês:"), self.month, self.year, self.state_badge):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.b_weights)
        row.addWidget(self.b_close)
        bar.lay.addLayout(row)
        self.body.addWidget(bar)

        top = QHBoxLayout()
        top.setSpacing(14)
        self.score_card = Card("Nota final")
        self.ring = RingGauge()
        self.ring.setMinimumHeight(170)
        self.class_label = label("", "h2")
        self.note = label("", "muted", wrap=True)
        self.score_card.add(self.ring)
        self.score_card.add(self.class_label)
        self.score_card.add(self.note)
        top.addWidget(self.score_card, 2)
        crit = Card("Critérios, pesos e resultados")
        self.ctable = make_table(["Critério", "Peso", "Resultado", "Resumo"], stretch=3, min_height=230)
        crit.add(self.ctable)
        self.formula_note = label("", "muted", wrap=True)
        crit.add(self.formula_note)
        top.addWidget(crit, 5)
        self.body.addLayout(top)

        det = QGridLayout()
        det.setSpacing(14)
        self.c_met = Card("Metas diárias cumpridas")
        self.l_met = label("", wrap=True)
        self.c_met.add(self.l_met)
        self.c_miss = Card("Metas diárias não cumpridas")
        self.l_miss = label("", wrap=True)
        self.c_miss.add(self.l_miss)
        self.c_odone = Card("Objetivos concluídos")
        self.l_odone = label("", wrap=True)
        self.c_odone.add(self.l_odone)
        self.c_opend = Card("Objetivos pendentes")
        self.l_opend = label("", wrap=True)
        self.c_opend.add(self.l_opend)
        det.addWidget(self.c_met, 0, 0)
        det.addWidget(self.c_miss, 0, 1)
        det.addWidget(self.c_odone, 1, 0)
        det.addWidget(self.c_opend, 1, 1)
        self.body.addLayout(det)
        self.bands = label("Classificação: Excelente ≥ 90 • Bom ≥ 75 • Atenção ≥ 50 • Ruim < 50. "
                           "“Meta concluída” é um selo extra quando a meta mensal de tempo foi atingida.", "muted", wrap=True)
        self.body.addWidget(self.bands)
        self.body.addStretch(1)
        self.refresh()

    @guarded
    def refresh(self, *_) -> None:
        y, m = self.year.value(), self.month.currentData()
        if m is None:
            return
        closed = self.ctx.evaluation.get_closed(y, m)
        today = self.ctx.clock.today()
        _, last = month_bounds(y, m)
        if closed:
            score, cls, goal_done = closed.score, closed.classification, closed.monthly_goal_completed
            criteria = closed.criteria
            self.state_badge.setText(f"Encerrada em {fmt_datetime(closed.closed_at)} • imutável")
            self.state_badge.setProperty("badge", "good")
            weights = closed.data.get("weights", {})
            self.note.setText("Esta avaliação foi encerrada e guarda um retrato dos dados usados. "
                              "Editar registros antigos não a altera.")
        else:
            res = self.ctx.evaluation.preview(y, m)
            score, cls, goal_done = res.score, res.classification, res.monthly_goal_completed
            criteria = [c.to_dict() for c in res.criteria]
            weights = dict(res.weights)
            self.state_badge.setText("Prévia (mês em andamento)" if today <= last else "Mês terminado — ainda não encerrada")
            self.state_badge.setProperty("badge", "warn")
            self.note.setText("Prévia calculada agora com os dados atuais." if score is not None else
                              "Sem metas nem objetivos neste mês: não há o que avaliar (não vira zero).")
        repolish(self.state_badge)
        if score is None:
            self.ring.set_value(None, "—", "sem dados")
            self.class_label.setText("Sem dados")
        else:
            self.ring.set_value(score, f"{score:.1f}", "de 100", _score_color(score))
            self.class_label.setText(cls + (" · Meta concluída" if goal_done else ""))
        can_close = (closed is None and today > last and score is not None)
        self.b_close.setEnabled(can_close)
        self.b_close.setToolTip("" if can_close else "Só é possível encerrar meses já terminados, com dados avaliáveis.")

        rows = []
        for c in criteria:
            rows.append([c["label"], f"{c['weight']:g}" if c["applicable"] else "—",
                         f"{c['score'] * 100:.0f}%" if c["score"] is not None else "n/a", c["summary"]])
        fill_table(self.ctable, rows)
        used = sum(c["weight"] for c in criteria if c["applicable"] and c["weight"] > 0)
        self.formula_note.setText(f"Nota = média ponderada dos critérios aplicáveis (soma dos pesos usados: {used:g}). "
                                  f"Critérios sem dados no mês ficam de fora e não viram zero. Fórmula: {ev.FORMULA_VERSION}.")
        by = {c["key"]: c for c in criteria}
        dg = by.get("daily_goals", {})
        self.l_met.setText(_dates_text(dg.get("detail", {}).get("met_dates", [])) if dg.get("applicable") else "Sem metas diárias no período.")
        self.l_miss.setText(_dates_text(dg.get("detail", {}).get("missed_dates", [])) if dg.get("applicable") else "Sem metas diárias no período.")
        ob = by.get("objectives", {})
        det = ob.get("detail", {}) if ob.get("applicable") else {}
        self.l_odone.setText("\n".join("• " + t for t in det.get("completed", [])) or "—")
        self.l_opend.setText("\n".join("• " + t for t in det.get("pending", [])) or "—")

    @guarded
    def on_close(self) -> None:
        y, m = self.year.value(), self.month.currentData()
        if confirm(self, "Encerrar avaliação",
                   f"Encerrar a avaliação de {MONTHS_PT[m - 1]}/{y}? Depois de encerrada, ela não poderá ser reaberta nem alterada.",
                   "Encerrar"):
            self.ctx.evaluation.close_month(y, m)
            self.toast("Avaliação encerrada")


class AnnualPage(Page):
    KEY, TITLE = "indice", "Índice anual"
    TOPICS = ("evaluation", "all")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        self.body.addWidget(PageHeader("Índice anual", "Média simples das avaliações mensais encerradas"))
        bar = Card()
        row = QHBoxLayout()
        self.year = QSpinBox()
        self.year.setRange(2000, 2200)
        self.year.setValue(ctx.clock.today().year)
        self.year.valueChanged.connect(self.refresh)
        row.addWidget(label("Ano:"))
        row.addWidget(self.year)
        row.addStretch(1)
        bar.lay.addLayout(row)
        self.body.addWidget(bar)
        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.t_avg = StatTile("Média anual")
        self.t_best = StatTile("Melhor mês")
        self.t_worst = StatTile("Pior mês")
        self.t_n = StatTile("Meses avaliados")
        for t in (self.t_avg, self.t_best, self.t_worst, self.t_n):
            tiles.addWidget(t, 1)
        self.body.addLayout(tiles)
        self.chart_card = Card("Comparativo entre os meses")
        self.chart = BarChart(fmt=lambda v: f"{v:.0f}")
        self.chart.setMinimumHeight(240)
        self.chart_card.add(self.chart)
        self.chart_card.add(label("Meses sem avaliação encerrada (incluindo futuros) ficam em branco e não entram na média como zero.",
                                  "muted", wrap=True))
        self.body.addWidget(self.chart_card)
        self.table = make_table(["Mês", "Nota", "Classificação", "Encerrada em"], stretch=0, min_height=200)
        self.body.addWidget(self.table)
        self.body.addStretch(1)
        self.refresh()

    def refresh(self, *_) -> None:
        y = self.year.value()
        idx = self.ctx.evaluation.annual_index(y)
        recs = {r.month: r for r in self.ctx.evaluation.closed_for_year(y)}
        pal = theme.current()
        if idx.average is None:
            self.t_avg.set("—", "Nenhuma avaliação encerrada neste ano")
            self.t_best.set("—")
            self.t_worst.set("—")
            self.t_n.set("0")
        else:
            self.t_avg.set(f"{idx.average:.1f}", "média simples", idx.average, _score_color(idx.average))
            self.t_best.set(f"{idx.best[1]:.1f}", MONTHS_PT[idx.best[0] - 1])
            self.t_worst.set(f"{idx.worst[1]:.1f}", MONTHS_PT[idx.worst[0] - 1])
            self.t_n.set(str(len(idx.months)), "de 12 meses")
        values = [recs[m].score if m in recs else 0 for m in range(1, 13)]
        colors = [_score_color(recs[m].score) if m in recs else None for m in range(1, 13)]
        tips = [f"{MONTHS_PT[m - 1]}: " + (f"{recs[m].score:.1f} ({recs[m].classification})" if m in recs else "sem avaliação")
                for m in range(1, 13)]
        self.chart.set_data(MONTHS_SHORT, values, None, colors, tips, animate=True)
        fill_table(self.table, [[MONTHS_PT[r.month - 1], f"{r.score:.1f}",
                                 r.classification + (" · Meta concluída" if r.monthly_goal_completed else ""),
                                 fmt_datetime(r.closed_at)] for r in recs.values()])
