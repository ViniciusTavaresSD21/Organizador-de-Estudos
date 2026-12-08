"""Exportação de relatórios para PDF (reportlab) e Excel (openpyxl)."""
from __future__ import annotations

import re
from pathlib import Path

from ..application.report_service import Report

_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean(value) -> str:
    return _ILLEGAL.sub("", "" if value is None else str(value))


# ===================================================================== PDF
def export_pdf(report: Report, path: Path | str, accent: str = "#1f7a4d") -> Path:
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table as RLTable, TableStyle, KeepTogether

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=styles["BodyText"], fontSize=8, leading=10)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")
    accent_c = colors.HexColor(accent)

    def esc(t) -> str:
        return _clean(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(15 * mm, 8 * mm, f"Organizador de Estudos — gerado em {report.generated_at}")
        canvas.drawRightString(doc.pagesize[0] - 15 * mm, 8 * mm, f"Página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=16 * mm, title=report.title,
                            author="Organizador de Estudos")
    width = landscape(A4)[0] - 30 * mm
    story = [Paragraph(esc(report.title), ParagraphStyle("t", parent=styles["Title"], textColor=accent_c, alignment=0)),
             Paragraph(esc(report.subtitle), styles["Normal"]), Spacer(1, 6)]

    if report.summary:
        data = [[Paragraph(f"<b>{esc(k)}</b>", cell), Paragraph(esc(v), cell)] for k, v in report.summary]
        half = (len(data) + 1) // 2
        left, right = data[:half], data[half:]
        right += [["", ""]] * (len(left) - len(right))
        rows = [l + r for l, r in zip(left, right)]
        t = RLTable(rows, colWidths=[width * 0.27, width * 0.23, width * 0.27, width * 0.23])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.lightgrey),
                               ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f3f6f4")),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        story += [t, Spacer(1, 10)]

    for chart in report.charts:
        if not chart.labels or not any(chart.values):
            continue
        labels = chart.labels[:40]
        values = chart.values[:40]
        d = Drawing(width, 150)
        d.add(String(0, 138, f"{chart.title}" + (f" ({chart.unit})" if chart.unit else ""),
                     fontSize=10, fontName="Helvetica-Bold"))
        bc = VerticalBarChart()
        bc.x, bc.y, bc.width, bc.height = 30, 28, width - 50, 95
        bc.data = [values]
        bc.categoryAxis.categoryNames = [_clean(l)[:18] for l in labels]
        bc.categoryAxis.labels.fontSize = 6 if len(labels) > 12 else 7
        bc.categoryAxis.labels.angle = 30 if len(labels) > 8 else 0
        bc.categoryAxis.labels.boxAnchor = "ne" if len(labels) > 8 else "n"
        bc.valueAxis.valueMin = 0
        bc.valueAxis.labels.fontSize = 7
        bc.bars[0].fillColor = accent_c
        bc.barWidth = 6
        d.add(bc)
        story += [KeepTogether([d]), Spacer(1, 8)]

    for table in report.tables:
        story.append(Paragraph(esc(table.heading), ParagraphStyle("h", parent=styles["Heading3"], textColor=accent_c)))
        if not table.rows:
            story += [Paragraph("Sem registros.", styles["Italic"]), Spacer(1, 6)]
            continue
        n = len(table.columns)
        data = [[Paragraph(esc(c), head) for c in table.columns]]
        data += [[Paragraph(esc(v), cell) for v in row] for row in table.rows]
        t = RLTable(data, colWidths=[width / n] * n, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), accent_c),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f6f4")]),
                               ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [t, Spacer(1, 8)]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return path


# ==================================================================== Excel
def export_xlsx(report: Report, path: Path | str, accent: str = "1F7A4D") -> Path:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    fill = PatternFill("solid", fgColor=accent.lstrip("#"))
    white = Font(bold=True, color="FFFFFF")

    ws["A1"] = _clean(report.title)
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = _clean(report.subtitle)
    ws["A3"] = f"Gerado em {report.generated_at}"
    r = 5
    for k, v in report.summary:
        ws.cell(r, 1, _clean(k)).font = Font(bold=True)
        ws.cell(r, 2, _clean(v))
        r += 1
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 32

    used_names = {"Resumo"}

    def sheet_name(base: str) -> str:
        name = re.sub(r"[\\/*?:\[\]]", " ", base)[:28].strip() or "Dados"
        cand, i = name, 2
        while cand in used_names:
            cand = f"{name[:25]} {i}"
            i += 1
        used_names.add(cand)
        return cand

    for table in report.tables:
        sh = wb.create_sheet(sheet_name(table.heading))
        for c, name in enumerate(table.columns, 1):
            cell = sh.cell(1, c, _clean(name))
            cell.fill, cell.font = fill, white
            cell.alignment = Alignment(vertical="center")
        for ri, row in enumerate(table.rows, 2):
            for c, v in enumerate(row, 1):
                sh.cell(ri, c, _clean(v)).alignment = Alignment(wrap_text=True, vertical="top")
        for c, name in enumerate(table.columns, 1):
            longest = max([len(_clean(name))] + [len(_clean(row[c - 1])) for row in table.rows] if table.rows else [len(_clean(name))])
            sh.column_dimensions[get_column_letter(c)].width = min(60, max(12, longest + 2))
        sh.freeze_panes = "A2"

    for chart in report.charts:
        if not chart.labels or not any(chart.values):
            continue
        sh = wb.create_sheet(sheet_name("Gráfico " + chart.title))
        sh.append(["Item", chart.unit or "Valor"])
        for lab, val in zip(chart.labels, chart.values):
            sh.append([_clean(lab), val])
        bar = BarChart()
        bar.title = chart.title
        bar.add_data(Reference(sh, min_col=2, min_row=1, max_row=len(chart.labels) + 1), titles_from_data=True)
        bar.set_categories(Reference(sh, min_col=1, min_row=2, max_row=len(chart.labels) + 1))
        bar.legend = None
        bar.width, bar.height = 24, 11
        sh.add_chart(bar, "D2")
        sh.column_dimensions["A"].width = 30
    wb.save(path)
    return path
