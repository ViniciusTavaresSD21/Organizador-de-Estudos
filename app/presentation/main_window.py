"""Janela principal: menu lateral fixo, páginas, temas, notificações e temporizadores."""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFrame, QGraphicsOpacityEffect, QHBoxLayout,
                               QLabel, QMainWindow, QMessageBox, QPushButton, QScrollArea, QStackedWidget,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from ..application.events import Topics
from ..config import APP_NAME
from ..domain.dates import fmt_clock
from ..domain.models import SessionState
from . import theme
from .pages.base import Page
from .pages.registry import PAGE_CLASSES
from .widgets.common import Toast, button, confirm, guarded, label, repolish, show_error

log = logging.getLogger(__name__)

NAV_ICONS = {"dashboard": "▦", "estudos": "⏱", "historico": "☰", "projetos": "❖", "calendario": "▤", "metas": "◎",
             "planejamento": "✔", "avaliacoes": "★", "indice": "◔", "cursos": "✎", "disciplinas": "❏",
             "boletins": "✉", "relatorios": "▥", "configuracoes": "⚙"}


def app_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pal = theme.current()
    p.setBrush(QColor(pal.accent))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setPen(QColor(pal.on_accent))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(34)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "OE")
    p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    def __init__(self, ctx, app: QApplication):
        super().__init__()
        self.ctx = ctx
        self.app = app
        self.setWindowTitle(APP_NAME)
        self.resize(1360, 860)
        self.setMinimumSize(1020, 640)
        self.pages: dict[str, Page] = {}
        self.dirty: set[str] = set()
        self._closing = False
        self._pending_recovery_checked = False

        root = QWidget()
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())
        self.stack = QStackedWidget()
        self.stack.setObjectName("pages")
        h.addWidget(self.stack, 1)
        self.toast = Toast(root)

        for cls in PAGE_CLASSES:
            page = cls(ctx, self)
            self.pages[cls.KEY] = page
            self.stack.addWidget(page)
        self.current_key = "dashboard"

        self.tray: Optional[QSystemTrayIcon] = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(app_icon(), self)
            self.tray.setToolTip(APP_NAME)
            self.tray.show()

        ctx.events.subscribe(self._on_event)
        self.apply_appearance()
        self.navigate("dashboard", animate=False)

        self.heartbeat_timer = QTimer(self)
        self.heartbeat_timer.setInterval(5000)
        self.heartbeat_timer.timeout.connect(self._heartbeat)
        self.heartbeat_timer.start()
        self.minute_timer = QTimer(self)
        self.minute_timer.setInterval(60_000)
        self.minute_timer.timeout.connect(self._minute_tick)
        self.minute_timer.start()
        self.mini_timer = QTimer(self)
        self.mini_timer.setInterval(500)
        self.mini_timer.timeout.connect(self._update_mini_timer)
        self.mini_timer.start()
        QTimer.singleShot(400, self._after_show)

    # ------------------------------------------------------------------ construção
    def _build_sidebar(self) -> QWidget:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(232)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(14, 18, 14, 14)
        lay.setSpacing(2)
        brand = QLabel("Organizador\nde Estudos")
        brand.setObjectName("brand")
        lay.addWidget(brand)
        lay.addSpacing(14)
        self.nav_buttons: dict[str, QPushButton] = {}
        self.nav_group = QButtonGroup(self)
        for cls in PAGE_CLASSES:
            b = QPushButton(f"  {NAV_ICONS.get(cls.KEY, '•')}   {cls.TITLE}")
            b.setProperty("nav", True)
            b.setProperty("active", False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=cls.KEY: self.navigate(k))
            lay.addWidget(b)
            self.nav_buttons[cls.KEY] = b
        lay.addStretch(1)
        self.mini = QPushButton("")
        self.mini.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mini.clicked.connect(lambda: self.navigate("estudos"))
        self.mini.hide()
        lay.addWidget(self.mini)
        self.theme_combo = QComboBox()
        for key, pal in theme.PALETTES.items():
            self.theme_combo.addItem(f"Tema {pal.name.lower()}", key)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_selected)
        lay.addWidget(label("Aparência", "muted"))
        lay.addWidget(self.theme_combo)
        return side

    # ------------------------------------------------------------------ navegação
    def navigate(self, key: str, animate: bool = True) -> None:
        if key not in self.pages:
            return
        self.current_key = key
        for k, b in self.nav_buttons.items():
            b.setProperty("active", k == key)
            repolish(b)
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.dirty.discard(key)
        self._safe_refresh(page)
        if animate:
            self._fade(page)

    def _fade(self, page: QWidget) -> None:
        eff = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", page)
        anim.setDuration(200)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _safe_refresh(self, page: Page) -> None:
        if self._closing:
            return
        try:
            page.refresh()
        except Exception as exc:        # noqa: BLE001 - uma tela com erro não derruba o programa
            log.exception("Falha ao atualizar a tela %s", page.KEY)
            show_error(self, exc)

    # ------------------------------------------------------------------ eventos
    def _on_event(self, topic: str) -> None:
        """Atualização automática: a tela visível recarrega; as demais ficam marcadas."""
        for key, page in self.pages.items():
            if topic == Topics.ALL or topic in page.TOPICS:
                self.dirty.add(key)
        if self.current_key in self.dirty:
            self.dirty.discard(self.current_key)
            QTimer.singleShot(0, lambda: self._safe_refresh(self.pages[self.current_key]))
        if topic == Topics.SETTINGS:
            self.apply_appearance()
        self._update_mini_timer()

    def refresh_all(self) -> None:
        self.dirty = set(self.pages) - {self.current_key}
        self._safe_refresh(self.pages[self.current_key])

    # ------------------------------------------------------------------ aparência
    def apply_appearance(self, animate: bool = False) -> None:
        font_pt = float(self.ctx.settings.get("font_size"))
        scale = int(self.ctx.settings.get("ui_scale")) / 100.0
        eff_pt = font_pt * scale
        pal = theme.current()
        self.app.setStyleSheet(theme.build_qss(pal, eff_pt, scale))
        self.setWindowIcon(app_icon())
        self.nav_buttons and [repolish(b) for b in self.nav_buttons.values()]
        self.mini.setStyleSheet(f"background:{pal.surface2}; border:1px solid {pal.accent}; border-radius:8px; "
                                f"padding:9px; color:{pal.text}; text-align:left;")

    def _on_theme_selected(self) -> None:
        key = self.theme_combo.currentData()
        if key == theme.current().key:
            return
        self.set_theme(key)

    def set_theme(self, key: str) -> None:
        """Troca o tema com transição suave (cross-fade de uma captura da janela)."""
        snap = QLabel(self.centralWidget())
        snap.setPixmap(self.centralWidget().grab())
        snap.setGeometry(self.centralWidget().rect())
        snap.show()
        snap.raise_()
        theme.set_current(key)
        self.apply_appearance()
        for page in self.pages.values():
            try:
                page.on_theme_changed()
            except Exception:        # noqa: BLE001
                log.exception("on_theme_changed falhou em %s", page.KEY)
        eff = QGraphicsOpacityEffect(snap)
        snap.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", snap)
        anim.setDuration(420)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        anim.finished.connect(snap.deleteLater)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        idx = self.theme_combo.findData(key)
        if idx >= 0 and self.theme_combo.currentIndex() != idx:
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentIndex(idx)
            self.theme_combo.blockSignals(False)
        if self.tray:
            self.tray.setIcon(app_icon())

    # ------------------------------------------------------------------ temporizadores
    def _heartbeat(self) -> None:
        if self._closing:
            return
        try:
            if self.ctx.study.heartbeat() == "auto_paused":
                self.toast.show_message("O computador ficou inativo: a sessão foi pausada sem contar o intervalo.", "warn", 6000)
        except Exception:               # noqa: BLE001
            log.exception("Falha no batimento do cronômetro")

    def _minute_tick(self) -> None:
        if self._closing:
            return
        try:
            self.ctx.periodic_tick()
            self.check_notifications()
        except Exception:               # noqa: BLE001
            log.exception("Falha na verificação periódica")

    def _update_mini_timer(self) -> None:
        if self._closing:
            return
        view = self.ctx.study.current()
        if view is None:
            self.mini.hide()
            return
        icon = {SessionState.RUNNING: "●", SessionState.PAUSED: "❚❚", SessionState.FINISHING: "■"}[view.state]
        self.mini.setText(f"{icon}  {fmt_clock(view.elapsed_seconds)}\n{view.state.label}")
        self.mini.show()

    def check_notifications(self) -> None:
        for n in self.ctx.notifications.check():
            if self.tray:
                self.tray.showMessage(APP_NAME, n.message, QSystemTrayIcon.MessageIcon.Information, 8000)
            self.toast.show_message(n.message, "info", 6000)

    # ------------------------------------------------------------------ inicialização
    def _after_show(self) -> None:
        self.handle_pending_session()
        self.check_notifications()
        self.refresh_all()

    def handle_pending_session(self) -> None:
        view = self.ctx.study.current()
        if view is None or self._pending_recovery_checked:
            return
        self._pending_recovery_checked = True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Sessão de estudo pendente")
        box.setText(f"Há uma sessão pendente com {fmt_clock(view.elapsed_seconds)} acumulados.")
        box.setInformativeText("O tempo em que o programa esteve fechado não foi contabilizado. "
                               "Deseja continuar a sessão ou excluí-la?")
        keep = box.addButton("Continuar sessão", QMessageBox.ButtonRole.AcceptRole)
        drop = box.addButton("Excluir sessão", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Decidir depois (manter pausada)", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        try:
            if box.clickedButton() is keep:
                if view.state == SessionState.PAUSED:
                    self.ctx.study.resume()
                elif view.state == SessionState.FINISHING:
                    self.ctx.study.reopen_after_form()
                    self.ctx.study.resume()
            elif box.clickedButton() is drop:
                if confirm(self, "Excluir sessão pendente", "Excluir a sessão pendente sem salvar? O tempo será perdido.",
                           "Excluir", danger=True):
                    self.ctx.study.cancel()
        except Exception as exc:        # noqa: BLE001
            show_error(self, exc)

    # ------------------------------------------------------------------ fechamento
    def closeEvent(self, event) -> None:
        if self._closing:
            event.accept()
            return
        view = self.ctx.study.current()
        if view is not None and view.state == SessionState.RUNNING:
            if not confirm(self, "Sessão em andamento",
                           "Há uma sessão de estudo em andamento. Ao fechar, ela será salva como pausada e o tempo "
                           "com o programa fechado não será contabilizado.", "Fechar o programa"):
                event.ignore()
                return
        self._closing = True
        try:
            self.ctx.shutdown()
        finally:
            if self.tray:
                self.tray.hide()
        event.accept()
