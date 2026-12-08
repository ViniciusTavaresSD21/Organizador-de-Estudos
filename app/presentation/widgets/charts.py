"""Gráficos desenhados com QPainter (sem dependências extras). Sempre recebem dados reais."""
from __future__ import annotations

from typing import Callable, Optional, Sequence

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .. import theme


class _Animated(QWidget):
    """Base com animação de entrada (0→1) reutilizável."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._t = 1.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(520)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    def _on_anim(self, v):
        self._t = float(v)
        self.update()

    def animate(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()


def _qc(hex_or_color, alpha: Optional[int] = None) -> QColor:
    c = QColor(hex_or_color)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


class BarChart(_Animated):
    """Barras verticais com marcadores de meta opcionais e dica ao passar o mouse."""

    def __init__(self, parent=None, fmt: Optional[Callable[[float], str]] = None, empty_text="Sem dados no período"):
        super().__init__(parent)
        self.labels: list[str] = []
        self.values: list[float] = []
        self.markers: list[Optional[float]] = []
        self.colors: list[Optional[str]] = []
        self.tips: list[str] = []
        self.fmt = fmt or (lambda v: f"{v:.1f}")
        self.empty_text = empty_text
        self.setMinimumHeight(170)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, labels: Sequence[str], values: Sequence[float], markers: Optional[Sequence[Optional[float]]] = None,
                 colors: Optional[Sequence[Optional[str]]] = None, tips: Optional[Sequence[str]] = None,
                 animate: bool = True) -> None:
        self.labels, self.values = list(labels), [float(v) for v in values]
        self.markers = list(markers) if markers else [None] * len(self.values)
        self.colors = list(colors) if colors else [None] * len(self.values)
        self.tips = list(tips) if tips else [f"{l}: {self.fmt(v)}" for l, v in zip(self.labels, self.values)]
        if animate:
            self.animate()
        else:
            self._t = 1.0
            self.update()

    def _plot_rect(self) -> QRectF:
        fm = QFontMetrics(self.font())
        return QRectF(fm.horizontalAdvance("0000") + 10, 8, self.width() - fm.horizontalAdvance("0000") - 18,
                      self.height() - fm.height() - 18)

    def _top(self) -> float:
        peak = max([*self.values, *[m for m in self.markers if m], 0.0001])
        return peak * 1.12

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.current()
        if not self.values or not any(self.values) and not any(self.markers):
            p.setPen(_qc(pal.muted))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.empty_text)
            return
        r = self._plot_rect()
        top = self._top()
        fm = QFontMetrics(self.font())
        # grade
        for i in range(5):
            y = r.bottom() - r.height() * i / 4
            p.setPen(QPen(_qc(pal.border, 140), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(_qc(pal.muted))
            txt = self.fmt(top * i / 4)
            p.drawText(QRectF(0, y - fm.height() / 2, r.left() - 6, fm.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, txt)
        n = len(self.values)
        slot = r.width() / n
        bw = max(3.0, min(40.0, slot * 0.62))
        step = max(1, int(fm.horizontalAdvance("00/00") * 1.3 / max(slot, 1)) + 1) if n > 1 else 1
        for i, v in enumerate(self.values):
            cx = r.left() + slot * (i + 0.5)
            h = r.height() * (v / top) * self._t
            col = _qc(self.colors[i] or pal.accent)
            if v > 0:
                rect = QRectF(cx - bw / 2, r.bottom() - h, bw, max(h, 2))
                path = QPainterPath()
                path.addRoundedRect(rect, min(5, bw / 2), min(5, bw / 2))
                p.fillPath(path, col)
            m = self.markers[i]
            if m:
                my = r.bottom() - r.height() * (m / top)
                p.setPen(QPen(_qc(pal.warn), 2))
                p.drawLine(QPointF(cx - bw / 2 - 2, my), QPointF(cx + bw / 2 + 2, my))
            if i % step == 0:
                p.setPen(_qc(pal.muted))
                p.drawText(QRectF(cx - slot * step / 2, r.bottom() + 4, slot * step, fm.height() + 2),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.labels[i])

    def mouseMoveEvent(self, e):
        if not self.values:
            return
        r = self._plot_rect()
        idx = int((e.position().x() - r.left()) / (r.width() / len(self.values)))
        if 0 <= idx < len(self.values):
            QToolTip.showText(e.globalPosition().toPoint(), self.tips[idx], self)
        else:
            QToolTip.hideText()


class HBarChart(_Animated):
    """Barras horizontais com rótulo e valor (categorias, projetos...)."""

    ROW = 30

    def __init__(self, parent=None, fmt: Optional[Callable[[float], str]] = None, empty_text="Sem dados no período"):
        super().__init__(parent)
        self.items: list[tuple[str, float, Optional[str]]] = []
        self.fmt = fmt or (lambda v: f"{v:.1f}")
        self.max_value: Optional[float] = None
        self.empty_text = empty_text
        self.setMinimumHeight(80)

    def set_data(self, items: Sequence[tuple], max_value: Optional[float] = None, animate: bool = True) -> None:
        self.items = [(i[0], float(i[1]), i[2] if len(i) > 2 else None) for i in items]
        self.max_value = max_value
        self.setMinimumHeight(max(80, len(self.items) * self.ROW + 8))
        if animate:
            self.animate()
        else:
            self._t = 1.0
            self.update()

    def sizeHint(self):
        return QSize(300, max(80, len(self.items) * self.ROW + 8))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.current()
        if not self.items:
            p.setPen(_qc(pal.muted))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.empty_text)
            return
        fm = QFontMetrics(self.font())
        label_w = min(self.width() * 0.34, max(fm.horizontalAdvance(i[0]) for i in self.items) + 10)
        val_w = max(fm.horizontalAdvance(self.fmt(i[1])) for i in self.items) + 10
        peak = self.max_value or max(max(i[1] for i in self.items), 0.0001)
        bar_l, bar_r = label_w + 6, self.width() - val_w - 6
        for k, (label, v, color) in enumerate(self.items):
            y = 4 + k * self.ROW
            p.setPen(_qc(pal.text))
            p.drawText(QRectF(0, y, label_w, self.ROW - 6), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(label, Qt.TextElideMode.ElideRight, int(label_w)))
            track = QRectF(bar_l, y + 6, max(10, bar_r - bar_l), self.ROW - 18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_qc(pal.bg))
            p.drawRoundedRect(track, 5, 5)
            w = track.width() * min(1.0, v / peak) * self._t
            if w > 0:
                p.setBrush(_qc(color or pal.accent))
                p.drawRoundedRect(QRectF(track.left(), track.top(), max(w, 4), track.height()), 5, 5)
            p.setPen(_qc(pal.muted))
            p.drawText(QRectF(self.width() - val_w, y, val_w, self.ROW - 6),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.fmt(v))


class RingGauge(_Animated):
    """Indicador circular de 0 a 100 (ou além, limitado visualmente)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.value: Optional[float] = None
        self.center_text = "—"
        self.caption = ""
        self.color: Optional[str] = None
        self.setMinimumSize(140, 140)

    def set_value(self, value: Optional[float], center_text: str, caption: str = "", color: Optional[str] = None,
                  animate: bool = True) -> None:
        self.value, self.center_text, self.caption, self.color = value, center_text, caption, color
        if animate:
            self.animate()
        else:
            self._t = 1.0
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.current()
        side = min(self.width(), self.height()) - 14
        rect = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        pen_w = max(8.0, side * 0.1)
        rect.adjust(pen_w / 2, pen_w / 2, -pen_w / 2, -pen_w / 2)
        p.setPen(QPen(_qc(pal.bg), pen_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 0, 360 * 16)
        if self.value is not None and self.value > 0:
            span = -int(360 * 16 * min(100.0, self.value) / 100.0 * self._t)
            p.setPen(QPen(_qc(self.color or pal.accent), pen_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(rect, 90 * 16, span)
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.7)
        p.setFont(f)
        p.setPen(_qc(pal.text))
        bh = QFontMetrics(f).height()
        cx, cy = rect.center().x(), rect.center().y()
        shift = bh * 0.3 if self.caption else 0
        p.drawText(QRectF(rect.left(), cy - bh / 2 - shift, rect.width(), bh), Qt.AlignmentFlag.AlignCenter,
                   self.center_text)
        if self.caption:
            f2 = QFont(self.font())
            f2.setPointSizeF(max(7.0, f2.pointSizeF() * 0.9))
            p.setFont(f2)
            p.setPen(_qc(pal.muted))
            p.drawText(QRectF(rect.left(), cy + bh / 2 - shift, rect.width(), QFontMetrics(f2).height() + 2),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.caption)


class LineChart(_Animated):
    """Linha com pontos (usada para comparar meses)."""

    def __init__(self, parent=None, fmt: Optional[Callable[[float], str]] = None):
        super().__init__(parent)
        self.labels: list[str] = []
        self.values: list[Optional[float]] = []
        self.fmt = fmt or (lambda v: f"{v:.0f}")
        self.setMinimumHeight(170)

    def set_data(self, labels, values, animate=True):
        self.labels, self.values = list(labels), list(values)
        if animate:
            self.animate()
        else:
            self._t = 1.0
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.current()
        fm = QFontMetrics(self.font())
        left = fm.horizontalAdvance("100") + 12
        r = QRectF(left, 10, self.width() - left - 12, self.height() - fm.height() - 22)
        for i in range(5):
            y = r.bottom() - r.height() * i / 4
            p.setPen(QPen(_qc(pal.border, 140), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(_qc(pal.muted))
            p.drawText(QRectF(0, y - fm.height() / 2, left - 6, fm.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(i * 25))
        n = len(self.values)
        if n == 0:
            return
        slot = r.width() / n
        pts = []
        for i, v in enumerate(self.values):
            x = r.left() + slot * (i + 0.5)
            p.setPen(_qc(pal.muted))
            p.drawText(QRectF(x - slot / 2, r.bottom() + 5, slot, fm.height() + 2), Qt.AlignmentFlag.AlignCenter,
                       self.labels[i])
            pts.append(None if v is None else QPointF(x, r.bottom() - r.height() * min(100, v) / 100 * self._t))
        p.setPen(QPen(_qc(pal.accent), 2.2))
        prev = None
        for pt in pts:
            if pt is not None and prev is not None:
                p.drawLine(prev, pt)
            prev = pt
        p.setBrush(_qc(pal.accent))
        for pt, v in zip(pts, self.values):
            if pt is not None:
                p.setPen(QPen(_qc(pal.bg), 2))
                p.drawEllipse(pt, 5, 5)
