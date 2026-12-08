from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHeaderView, QScrollArea, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import theme


class Page(QWidget):
    """Base das telas. `refresh()` recarrega os dados do banco; é chamado ao abrir a tela
    e sempre que um serviço publica um evento relevante (atualização automática)."""

    KEY = ""
    TITLE = ""
    TOPICS: tuple = ("all",)

    def __init__(self, ctx, host):
        super().__init__()
        self.setObjectName("pageRoot")
        self.ctx = ctx
        self.host = host
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        inner = QWidget()
        inner.setObjectName("pageRoot")
        scroll.setWidget(inner)
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(30, 26, 30, 26)
        self.body.setSpacing(16)

    def toast(self, text: str, kind: str = "good") -> None:
        self.host.toast.show_message(text, kind)

    def refresh(self) -> None:           # sobrescrever
        pass

    def on_theme_changed(self) -> None:  # sobrescrever quando houver cores fixas
        self.refresh()


def make_table(headers: Sequence[str], stretch: Optional[int] = None, min_height: int = 160) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(list(headers))
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setAlternatingRowColors(True)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(34)
    t.setShowGrid(False)
    t.setWordWrap(False)
    t.setMinimumHeight(min_height)
    hh = t.horizontalHeader()
    hh.setHighlightSections(False)
    hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    if stretch is not None:
        hh.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    return t


def fill_table(t: QTableWidget, rows: Sequence[Sequence], ids: Optional[Sequence] = None,
               colors: Optional[Sequence[Optional[str]]] = None) -> None:
    """rows: listas de textos. ids: valor guardado em UserRole da 1ª coluna. colors: cor do texto por linha."""
    t.setSortingEnabled(False)
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            item = QTableWidgetItem("" if value is None else str(value))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if c == 0 and ids is not None:
                item.setData(Qt.ItemDataRole.UserRole, ids[r])
            if colors and colors[r]:
                item.setForeground(QColor(colors[r]))
            t.setItem(r, c, item)


def selected_id(t: QTableWidget):
    row = t.currentRow()
    if row < 0 or t.item(row, 0) is None:
        return None
    return t.item(row, 0).data(Qt.ItemDataRole.UserRole)
