"""Dashboard: visão geral com indicadores, gráficos, cobranças e prazos."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ...domain.dates import MONTHS_PT, WEEKDAYS_SHORT, fmt_date, fmt_hm, fmt_percent
from ...domain.models import DayGoalStatus
from .. import theme
from ..widgets.charts import BarChart, RingGauge
from ..widgets.common import (AnimatedBar, Card, PageHeader, StatTile, badge, button, clear_layout, label, repolish)
from .base import Page

STATUS_BADGE = {DayGoalStatus.CUMPRIDA: "good", DayGoalStatus.NAO_CUMPRIDA: "bad", DayGoalStatus.EM_ANDAMENTO: "warn",
                DayGoalStatus.SEM_META: "neutral", DayGoalStatus.FUTURA: "neutral"}
SEVERITY_COLOR = {"good": "good", "warn": "warn", "bad": "bad", "info": "info"}


class DashboardPage(Page):
    KEY, TITLE = "dashboard", "Dashboard"
    TOPICS = ("study", "session", "projects", "goals", "planning", "evaluation", "academic", "settings",
              "notifications")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        self.header = PageHeader("Dashboard", "")
        self.body.addWidget(self.header)

        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.t_today = StatTile("Estudado hoje")
        self.t_month = StatTile("Estudado no mês")
        self.t_goal = StatTile("Meta mensal")
        self.t_remaining = StatTile("Tempo restante")
        for t in (self.t_today, self.t_month, self.t_goal, self.t_remaining):
            tiles.addWidget(t, 1)
        self.body.addLayout(tiles)

        self.msg_card = Card("Cobranças")
        self.msg_box = QVBoxLayout()
        self.msg_box.setSpacing(8)
        self.msg_card.lay.addLayout(self.msg_box)
        self.body.addWidget(self.msg_card)

        mid = QHBoxLayout()
        mid.setSpacing(14)
        self.days_card = Card("Últimos 14 dias  (traço amarelo = meta do dia)")
        self.days_chart = BarChart(fmt=lambda v: fmt_hm(v))
        self.days_chart.setMinimumHeight(210)
        self.days_card.add(self.days_chart, 1)
        self.days_legend = label("", "muted")
        self.days_card.add(self.days_legend)
        mid.addWidget(self.days_card, 3)

        self.eval_card = Card("Avaliação mensal (prévia)")
        self.ring = RingGauge()
        self.ring.setMinimumHeight(150)
        self.eval_card.add(self.ring)
        self.eval_label = label("", "h2")
        self.eval_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.eval_note = label("", "muted", wrap=True)
        self.eval_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.eval_card.add(self.eval_label)
        self.eval_card.add(self.eval_note)
        mid.addWidget(self.eval_card, 2)
        self.body.addLayout(mid)

        grid = QGridLayout()
        grid.setSpacing(14)
        self.goals_card = Card("Metas diárias")
        self.goals_body = QVBoxLayout()
        self.goals_card.lay.addLayout(self.goals_body)
        self.obj_card = Card("Objetivos pendentes")
        self.obj_body = QVBoxLayout()
        self.obj_card.lay.addLayout(self.obj_body)
        self.proj_card = Card("Projetos em andamento")
        self.proj_body = QVBoxLayout()
        self.proj_card.lay.addLayout(self.proj_body)
        self.dead_card = Card("Próximos prazos")
        self.dead_body = QVBoxLayout()
        self.dead_card.lay.addLayout(self.dead_body)
        grid.addWidget(self.goals_card, 0, 0)
        grid.addWidget(self.obj_card, 0, 1)
        grid.addWidget(self.proj_card, 1, 0)
        grid.addWidget(self.dead_card, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.body.addLayout(grid)
        self.body.addStretch(1)
        self.refresh()

    def _line(self, text: str, kind: str | None = None, sub: str = "") -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 2, 0, 2)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label(text, wrap=True))
        if sub:
            col.addWidget(label(sub, "muted", wrap=True))
        lay.addLayout(col, 1)
        if kind:
            lay.addWidget(badge(kind[0], kind[1]))
        return w

    def refresh(self) -> None:
        pal = theme.current()
        d = self.ctx.dashboard.load()
        today = d.today
        self.header.subtitle.setText(
            f"{MONTHS_PT[today.month - 1]} de {today.year} • hoje é {WEEKDAYS_SHORT[today.weekday()].lower()}, {fmt_date(today)}")

        # indicadores
        tgt = d.today_target
        self.t_today.set(fmt_hm(d.studied_today),
                         "Sem meta diária hoje" if tgt is None else f"Meta: {fmt_hm(tgt)} — {d.today_status.label}",
                         None if tgt is None else min(100, d.studied_today / tgt * 100),
                         pal.good if tgt and d.studied_today >= tgt else None)
        self.t_month.set(fmt_hm(d.studied_month), f"{MONTHS_PT[today.month - 1]} de {today.year}")
        m = d.monthly
        if m is None:
            self.t_goal.set("—", "Nenhuma meta mensal definida (tela Metas)")
            self.t_remaining.set("—", "Defina uma meta mensal para acompanhar")
        else:
            color = pal.good if m.completed else (pal.bad if d.monthly_at_risk else None)
            self.t_goal.set(fmt_hm(m.target_seconds), f"{fmt_percent(m.percent)} concluído", m.percent_capped, color)
            if m.completed:
                self.t_remaining.set("Concluída", "Meta mensal atingida", 100, pal.good)
            else:
                need = "inalcançável neste mês" if m.required_daily_seconds is None else \
                    f"Média necessária: {fmt_hm(m.required_daily_seconds)}/dia"
                self.t_remaining.set(fmt_hm(m.remaining_seconds), f"{m.days_left} dia(s) restantes • {need}")

        # cobranças
        clear_layout(self.msg_box)
        if not d.messages:
            self.msg_box.addWidget(label("Sem cobranças no momento." if self.ctx.settings.get("show_messages")
                                         else "Mensagens desativadas nas configurações.", "muted"))
        for msg in d.messages:
            row = QHBoxLayout()
            row.addWidget(badge({"good": "ÓTIMO", "warn": "ATENÇÃO", "bad": "ALERTA", "info": "LEMBRETE"}[msg.severity],
                                msg.severity))
            row.addWidget(label(msg.text, wrap=True), 1)
            w = QWidget()
            w.setLayout(row)
            self.msg_box.addWidget(w)

        # gráfico dos últimos 14 dias
        labels = [dd.strftime("%d/%m") for dd, *_ in d.last_days]
        colors = []
        for dd, studied, target, status in d.last_days:
            colors.append({DayGoalStatus.CUMPRIDA: pal.good, DayGoalStatus.NAO_CUMPRIDA: pal.bad}.get(status))
        self.days_chart.set_data(labels, [s for _, s, _t, _st in d.last_days], [t for _, _s, t, _st in d.last_days],
                                 colors, animate=True)
        self.days_legend.setText(f"Verde: meta cumprida • Vermelho: meta não cumprida • Neste mês: "
                                 f"{d.daily_met} cumprida(s), {d.daily_missed} não cumprida(s)")

        # avaliação
        ev = d.evaluation
        if ev.evaluable:
            col = pal.good if ev.score >= 75 else (pal.warn if ev.score >= 50 else pal.bad)
            self.ring.set_value(ev.score, f"{ev.score:.0f}", "de 100", col)
            self.eval_label.setText(ev.display_label)
            self.eval_note.setText("Prévia: ainda pode mudar até o fim do mês. A nota é fechada no mês seguinte.")
        else:
            self.ring.set_value(None, "—", "sem dados")
            self.eval_label.setText("Sem dados")
            self.eval_note.setText("Cadastre metas ou objetivos e estude para ver a prévia da avaliação.")

        # metas diárias
        clear_layout(self.goals_body)
        recurring = [g for g in self.ctx.goals.list_daily() if g.status.value == "ativa"]
        if not recurring:
            self.goals_body.addWidget(label("Nenhuma meta diária ativa.", "muted"))
        else:
            self.goals_body.addWidget(self._line("Hoje", (d.today_status.label, STATUS_BADGE[d.today_status]),
                                                 "" if tgt is None else f"{fmt_hm(d.studied_today)} de {fmt_hm(tgt)}"))
            self.goals_body.addWidget(self._line(f"No mês: {d.daily_met} cumprida(s)", None,
                                                 f"{d.daily_missed} não cumprida(s) — sem compensação entre dias"))

        # objetivos
        clear_layout(self.obj_body)
        pend = [(o, t) for o, t in d.pending_objectives if o.closed_at is None]
        if not pend:
            self.obj_body.addWidget(label("Nenhum objetivo pendente.", "muted"))
        for o, theme_name in pend[:6]:
            late = o.deadline < today
            self.obj_body.addWidget(self._line(o.title, ("Atrasado", "bad") if late else (fmt_date(o.deadline), "info"),
                                               f"{theme_name} • peso {o.weight:g}%" + (" • obrigatório" if o.is_mandatory else "")))
        if d.overdue_objectives:
            self.obj_body.addWidget(label(f"{d.overdue_objectives} objetivo(s) vencido(s) sem conclusão.", "muted"))

        # projetos
        clear_layout(self.proj_body)
        if not d.running_projects:
            self.proj_body.addWidget(label("Nenhum projeto em andamento.", "muted"))
        for p, pr in d.running_projects[:6]:
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(0, 2, 0, 2)
            lay.setSpacing(3)
            lay.addWidget(label(f"{p.name}  —  " + ("sem progresso definido" if pr.percent is None
                                                    else f"{pr.percent:.0f}% ({pr.done}/{pr.total})")))
            bar = AnimatedBar(w, 8)
            bar.set_value(pr.percent or 0)
            lay.addWidget(bar)
            self.proj_body.addWidget(w)

        # prazos
        clear_layout(self.dead_body)
        if not d.deadlines:
            self.dead_body.addWidget(label("Nenhum prazo nos próximos 14 dias.", "muted"))
        for dl in d.deadlines[:8]:
            self.dead_body.addWidget(self._line(f"{dl.title}", ("Vencido" if dl.overdue else fmt_date(dl.due),
                                                                "bad" if dl.overdue else "info"),
                                                f"{dl.kind.capitalize()}" + (f" • {dl.context}" if dl.context else "")))
