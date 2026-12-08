"""Relatórios com pré-visualização e exportação para PDF e Excel."""
from __future__ import annotations

from datetime import date
from html import escape
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QSpinBox, QTextBrowser

from ...application.report_service import REPORT_KINDS, Report
from ...domain.dates import MONTHS_PT, month_bounds
from ...infrastructure.exporters import export_pdf, export_xlsx
from .. import theme
from ..widgets.common import Card, PageHeader, button, date_edit, guarded, label, to_date, to_qdate
from .base import Page
from .projects import combo_select


def report_to_html(rep: Report) -> str:
    p = theme.current()
    css = (f"body{{color:{p.text};font-family:'Segoe UI',sans-serif}} h2{{color:{p.accent}}} h3{{color:{p.accent};margin-top:18px}}"
           f"table{{border-collapse:collapse;width:100%}} th{{background:{p.surface2};color:{p.muted};text-align:left;padding:6px}}"
           f"td{{border-bottom:1px solid {p.border};padding:6px}} .k{{color:{p.muted}}}")
    out = [f"<html><head><style>{css}</style></head><body><h2>{escape(rep.title)}</h2>",
           f"<p class='k'>{escape(rep.subtitle)} — gerado em {escape(rep.generated_at)}</p>"]
    if rep.summary:
        out.append("<table>" + "".join(f"<tr><td class='k' width='45%'>{escape(str(k))}</td><td><b>{escape(str(v))}</b></td></tr>"
                                        for k, v in rep.summary) + "</table>")
    for c in rep.charts:
        if c.labels and any(c.values):
            peak = max(c.values) or 1
            out.append(f"<h3>{escape(c.title)}</h3><table>")
            for lab, val in list(zip(c.labels, c.values))[:40]:
                w = max(1, int(val / peak * 100))
                out.append(f"<tr><td width='28%'>{escape(str(lab))}</td><td width='60%'>"
                           f"<div style='background:{p.accent};width:{w}%;height:10px'></div></td>"
                           f"<td>{val:g} {escape(c.unit)}</td></tr>")
            out.append("</table>")
    for t in rep.tables:
        out.append(f"<h3>{escape(t.heading)}</h3>")
        if not t.rows:
            out.append("<p class='k'>Sem registros.</p>")
            continue
        out.append("<table><tr>" + "".join(f"<th>{escape(str(c))}</th>" for c in t.columns) + "</tr>")
        for row in t.rows:
            out.append("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>")
        out.append("</table>")
    out.append("</body></html>")
    return "".join(out)


class ReportsPage(Page):
    KEY, TITLE = "relatorios", "Relatórios"
    TOPICS = ("study", "goals", "planning", "projects", "evaluation", "academic")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        self.body.addWidget(PageHeader("Relatórios", "Gere, visualize e exporte relatórios em PDF ou Excel"))
        card = Card()
        row = QHBoxLayout()
        self.kind = QComboBox()
        for key, name in REPORT_KINDS:
            self.kind.addItem(name, key)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        row.addWidget(label("Relatório:"))
        row.addWidget(self.kind, 1)
        card.lay.addLayout(row)
        today = ctx.clock.today()
        first, last = month_bounds(today.year, today.month)
        self.p_row = QHBoxLayout()
        self.month = QComboBox()
        for i, m in enumerate(MONTHS_PT, 1):
            self.month.addItem(m, i)
        self.month.setCurrentIndex(today.month - 1)
        self.year = QSpinBox()
        self.year.setRange(2000, 2200)
        self.year.setValue(today.year)
        self.start, self.end = date_edit(first), date_edit(last)
        self.project, self.plan, self.course, self.disc, self.period = (QComboBox() for _ in range(5))
        self.widgets = {
            "mensal": [("Mês", self.month), ("Ano", self.year)],
            "estudos": [("De", self.start), ("Até", self.end)],
            "categorias": [("De", self.start), ("Até", self.end)],
            "projetos": [("Projeto", self.project)],
            "objetivos": [("Planejamento", self.plan)],
            "cursos": [], "disciplinas": [("Curso", self.course)],
            "notas": [("Curso", self.course), ("Disciplina", self.disc), ("Período", self.period)],
        }
        card.lay.addLayout(self.p_row)
        btns = QHBoxLayout()
        btns.addWidget(button("Gerar / atualizar", "primary", self.generate))
        btns.addWidget(button("Exportar PDF", None, lambda: self.export("pdf")))
        btns.addWidget(button("Exportar Excel", None, lambda: self.export("xlsx")))
        btns.addStretch(1)
        card.lay.addLayout(btns)
        self.body.addWidget(card)
        self.view = QTextBrowser()
        self.view.setMinimumHeight(480)
        self.view.setOpenLinks(False)
        self.body.addWidget(self.view, 1)
        self.report: Optional[Report] = None
        self._built_for = None
        self.refresh()

    def _clear_params(self) -> None:
        while self.p_row.count():
            it = self.p_row.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)

    def _kind_changed(self) -> None:
        self._clear_params()
        for text, w in self.widgets[self.kind.currentData()]:
            self.p_row.addWidget(label(text))
            self.p_row.addWidget(w, 1 if isinstance(w, QComboBox) else 0)
            w.show()
        self.p_row.addStretch(1)

    def refresh(self) -> None:
        def reload(combo, first, items):
            cur = combo.currentData()
            combo.clear()
            combo.addItem(first, None)
            for text, v in items:
                combo.addItem(text, v)
            combo_select(combo, cur)
        reload(self.project, "Todos os projetos", [(p.name, p.id) for p in self.ctx.projects.list_projects()])
        reload(self.plan, "Todos os planejamentos", [(p.theme, p.id) for p in self.ctx.planning.list_plans()])
        reload(self.course, "Todos os cursos", [(c.name, c.id) for c in self.ctx.academic.list_courses()])
        reload(self.disc, "Todas as disciplinas", [(d.name, d.id) for d in self.ctx.academic.list_disciplines()])
        reload(self.period, "Todos os períodos", [(p.name, p.id) for p in self.ctx.academic.list_periods()])
        self._kind_changed()
        if self.report is not None:
            self.generate(quiet=True)

    def _params(self) -> dict:
        k = self.kind.currentData()
        if k == "mensal":
            return {"year": self.year.value(), "month": self.month.currentData()}
        if k in ("estudos", "categorias"):
            return {"start": to_date(self.start.date()), "end": to_date(self.end.date())}
        if k == "projetos":
            return {"project_id": self.project.currentData()}
        if k == "objetivos":
            return {"plan_id": self.plan.currentData()}
        if k == "disciplinas":
            return {"course_id": self.course.currentData()}
        if k == "notas":
            return {"course_id": self.course.currentData(), "discipline_id": self.disc.currentData(),
                    "period_id": self.period.currentData()}
        return {}

    @guarded
    def generate(self, quiet: bool = False) -> Optional[Report]:
        self.report = self.ctx.reports.build(self.kind.currentData(), **self._params())
        self.view.setHtml(report_to_html(self.report))
        if not quiet:
            self.toast("Relatório gerado")
        return self.report

    @guarded
    def export(self, fmt: str) -> None:
        rep = self.generate(quiet=True)
        if rep is None:
            return
        default = str(Path.home() / f"{rep.slug}.{fmt}")
        flt = "PDF (*.pdf)" if fmt == "pdf" else "Excel (*.xlsx)"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar relatório", default, flt)
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        pal = theme.current()
        (export_pdf if fmt == "pdf" else export_xlsx)(rep, path, pal.accent_dark)
        self.toast(f"Relatório exportado: {Path(path).name}")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
