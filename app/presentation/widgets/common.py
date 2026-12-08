"""Componentes reutilizáveis: cards, indicadores, barras animadas, avisos e utilitários de diálogo."""
from __future__ import annotations

import logging
from datetime import date
from typing import Callable, Optional

from PySide6.QtCore import (QDate, QEasingCurve, QObject, QParallelAnimationGroup, QPropertyAnimation, QRectF, QSize,
                            Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QDateEdit, QDialog, QDialogButtonBox, QFrame, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout,
                               QWidget)

from ...domain.errors import DomainError
from .. import theme

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- utilidades
def to_qdate(d: Optional[date]) -> QDate:
    return QDate(d.year, d.month, d.day) if d else QDate.currentDate()


def to_date(q: QDate) -> date:
    return date(q.year(), q.month(), q.day())


def set_variant(widget: QWidget, variant: str) -> QWidget:
    widget.setProperty("variant", variant)
    return widget


def button(text: str, variant: Optional[str] = None, slot: Optional[Callable] = None) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if variant:
        b.setProperty("variant", variant)
    if slot:
        b.clicked.connect(lambda _=False: slot())
    return b


def label(text: str = "", role: Optional[str] = None, wrap: bool = False) -> QLabel:
    l = QLabel(text)
    if role:
        l.setProperty("role", role)
    l.setWordWrap(wrap)
    return l


def badge(text: str, kind: str = "neutral") -> QLabel:
    l = QLabel(text)
    l.setProperty("badge", kind)
    l.setAlignment(Qt.AlignmentFlag.AlignCenter)
    l.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return l


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


# ------------------------------------------------------------ erros / diálogos
def show_error(parent: Optional[QWidget], exc: BaseException) -> None:
    if isinstance(exc, DomainError):
        QMessageBox.warning(parent, "Não foi possível concluir", str(exc))
    else:
        log.exception("Erro inesperado", exc_info=exc)
        QMessageBox.critical(parent, "Erro inesperado",
                             f"Ocorreu um erro inesperado e foi registrado no log.\n\n{type(exc).__name__}: {exc}")


def guarded(fn: Callable) -> Callable:
    """Decorador para slots: converte erros de domínio em avisos claros, sem derrubar a janela."""
    def wrapper(self, *args, **kwargs):
        try:
            return fn(self, *args, **kwargs)
        except Exception as exc:     # noqa: BLE001
            show_error(self if isinstance(self, QWidget) else None, exc)
            return None
    wrapper.__name__ = fn.__name__
    return wrapper


def confirm(parent: Optional[QWidget], title: str, text: str, yes: str = "Confirmar", danger: bool = False,
            detail: str = "") -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    if detail:
        box.setInformativeText(detail)
    yes_btn = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    if danger:
        yes_btn.setProperty("variant", "danger")
    box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(box.buttons()[-1])
    box.exec()
    return box.clickedButton() is yes_btn


def info(parent: Optional[QWidget], title: str, text: str) -> None:
    QMessageBox.information(parent, title, text)


class BaseDialog(QDialog):
    """Diálogo com título, formulário e botões Salvar/Cancelar."""

    def __init__(self, parent, title: str, ok_text: str = "Salvar", min_width: int = 460):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(min_width)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(20, 18, 20, 16)
        self.root.setSpacing(12)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        self.root.addLayout(self.body)
        self.buttons = QDialogButtonBox()
        self.ok_btn = self.buttons.addButton(ok_text, QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok_btn.setProperty("variant", "primary")
        self.cancel_btn = self.buttons.addButton("Cancelar", QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self._try_accept)
        self.buttons.rejected.connect(self.reject)
        self.root.addWidget(self.buttons)

    def validate(self) -> None:        # sobrescrever; lançar DomainError em caso de erro
        pass

    def _try_accept(self) -> None:
        try:
            self.validate()
        except Exception as exc:       # noqa: BLE001
            show_error(self, exc)
            return
        self.accept()


# -------------------------------------------------------------- animações
def fade_in(widget: QWidget, ms: int = 220) -> None:
    eff = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def done():
        widget.setGraphicsEffect(None)       # evita custo de renderização contínuo
    anim.finished.connect(done)
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)


class AnimatedBar(QWidget):
    """Barra de progresso com transição suave do valor."""

    def __init__(self, parent=None, height: int = 12):
        super().__init__(parent)
        self._value = 0.0
        self._shown = 0.0
        self._color: Optional[str] = None
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(450)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._tick)

    def _tick(self, v):
        self._shown = float(v)
        self.update()

    def set_value(self, value: Optional[float], color: Optional[str] = None) -> None:
        self._color = color
        target = max(0.0, min(100.0, value or 0.0))
        if abs(target - self._value) < 0.01 and self._shown == target:
            return
        self._value = target
        self._anim.stop()
        self._anim.setStartValue(self._shown)
        self._anim.setEndValue(target)
        self._anim.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.current()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QColor(pal.border))
        p.setBrush(QColor(pal.bg))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if self._shown > 0:
            w = max(r.height(), r.width() * self._shown / 100.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._color or pal.accent))
            p.drawRoundedRect(QRectF(r.left(), r.top(), w, r.height()), r.height() / 2, r.height() / 2)


class Collapsible(QWidget):
    """Painel que expande/recolhe com animação suave."""

    def __init__(self, title: str, content: QWidget, expanded: bool = False, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.toggle = QPushButton(("▾  " if expanded else "▸  ") + title)
        self.toggle.setProperty("variant", "ghost")
        self.toggle.setStyleSheet("text-align:left;")
        self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle.clicked.connect(self._on_toggle)
        self.title = title
        self.content = content
        self.expanded = expanded
        self.content.setMaximumHeight(16777215 if expanded else 0)
        self.content.setVisible(True)
        lay.addWidget(self.toggle)
        lay.addWidget(self.content)
        self._anim = QPropertyAnimation(self.content, b"maximumHeight", self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

    def _on_toggle(self):
        self.expanded = not self.expanded
        self.toggle.setText(("▾  " if self.expanded else "▸  ") + self.title)
        self._anim.stop()
        target = self.content.sizeHint().height() + 8
        self._anim.setStartValue(self.content.height() if self.expanded else target)
        self._anim.setEndValue(target if self.expanded else 0)
        if self.expanded:
            self._anim.finished.connect(self._free_height)
        self._anim.start()

    def _free_height(self):
        try:
            self._anim.finished.disconnect(self._free_height)
        except (RuntimeError, TypeError):
            pass
        if self.expanded:
            self.content.setMaximumHeight(16777215)


class Toast(QLabel):
    """Aviso discreto que surge e some (feedback visual das ações)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._eff)
        self._anim = QPropertyAnimation(self._eff, b"opacity", self)
        self._anim.finished.connect(self._anim_done)
        self._hiding = False

    def show_message(self, text: str, kind: str = "good", ms: int = 2600) -> None:
        pal = theme.current()
        color = {"good": pal.good, "bad": pal.bad, "warn": pal.warn, "info": pal.info}.get(kind, pal.accent)
        self.setStyleSheet(f"background:{pal.surface2}; color:{pal.text}; border:1px solid {color};"
                           f"border-left:5px solid {color}; border-radius:8px; padding:10px 18px;")
        self.setText(text)
        self.adjustSize()
        p = self.parentWidget()
        self.move(p.width() - self.width() - 24, p.height() - self.height() - 24)
        self.raise_()
        self.show()
        self._anim.stop()
        self._anim.setDuration(180)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._hiding = False
        self._anim.start()
        self._timer.start(ms)

    def _fade_out(self):
        self._anim.stop()
        self._anim.setDuration(380)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._hiding = True
        self._anim.start()

    def _anim_done(self):
        if getattr(self, "_hiding", False):
            self.hide()


# ---------------------------------------------------------------- blocos
class Card(QFrame):
    def __init__(self, title: str = "", parent=None, flat: bool = False):
        super().__init__(parent)
        self.setProperty("card", True)
        if flat:
            self.setProperty("flat", True)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 14, 16, 14)
        self.lay.setSpacing(8)
        self.title_label: Optional[QLabel] = None
        if title:
            self.title_label = label(title, "h2")
            self.lay.addWidget(self.title_label)

    def add(self, w: QWidget, stretch: int = 0) -> QWidget:
        self.lay.addWidget(w, stretch)
        return w


class StatTile(Card):
    """Card de indicador: rótulo, valor grande e sub-texto."""

    def __init__(self, caption: str, parent=None):
        super().__init__("", parent)
        self.lay.setSpacing(2)
        self.caption = label(caption, "muted")
        self.value = label("—", "big")
        self.sub = label("", "muted", wrap=True)
        self.lay.addWidget(self.caption)
        self.lay.addWidget(self.value)
        self.bar = AnimatedBar(self, 8)
        self.bar.hide()
        self.lay.addWidget(self.bar)
        self.lay.addWidget(self.sub)
        self.lay.addStretch(1)

    def set(self, value: str, sub: str = "", percent: Optional[float] = None, color: Optional[str] = None) -> None:
        self.value.setText(value)
        self.sub.setText(sub)
        if percent is None:
            self.bar.hide()
        else:
            self.bar.show()
            self.bar.set_value(percent, color)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, "h1"))
        self.subtitle = label(subtitle, "muted")
        col.addWidget(self.subtitle)
        lay.addLayout(col, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def add_action(self, b: QPushButton) -> QPushButton:
        self.actions.addWidget(b)
        return b


class OptionalDate(QWidget):
    """Data opcional: caixa de seleção + seletor de data."""
    changed = Signal()

    def __init__(self, text: str = "Definir", initial: Optional[date] = None, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.check = QCheckBox(text)
        self.edit = QDateEdit()
        self.edit.setCalendarPopup(True)
        self.edit.setDisplayFormat("dd/MM/yyyy")
        self.edit.setDate(to_qdate(initial))
        self.edit.setEnabled(initial is not None)
        self.check.setChecked(initial is not None)
        self.check.toggled.connect(self.edit.setEnabled)
        self.check.toggled.connect(lambda _: self.changed.emit())
        self.edit.dateChanged.connect(lambda _: self.changed.emit())
        lay.addWidget(self.check)
        lay.addWidget(self.edit, 1)

    def value(self) -> Optional[date]:
        return to_date(self.edit.date()) if self.check.isChecked() else None


def date_edit(initial: Optional[date] = None) -> QDateEdit:
    e = QDateEdit()
    e.setCalendarPopup(True)
    e.setDisplayFormat("dd/MM/yyyy")
    e.setDate(to_qdate(initial))
    return e


class DurationEdit(QWidget):
    """Horas + minutos."""

    def __init__(self, minutes: int = 60, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.h = QSpinBox()
        self.h.setRange(0, 744)
        self.h.setSuffix(" h")
        self.m = QSpinBox()
        self.m.setRange(0, 59)
        self.m.setSuffix(" min")
        self.h.setValue(minutes // 60)
        self.m.setValue(minutes % 60)
        lay.addWidget(self.h)
        lay.addWidget(self.m)
        lay.addStretch(1)

    def minutes(self) -> int:
        return self.h.value() * 60 + self.m.value()

    def set_minutes(self, minutes: int) -> None:
        self.h.setValue(minutes // 60)
        self.m.setValue(minutes % 60)
