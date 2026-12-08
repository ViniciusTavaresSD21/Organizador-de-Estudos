"""Testes da interface (Qt offscreen): telas, temas, atualização automática e botões com ação."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QPushButton

from app.application.context import AppContext
from app.config import Paths
from app.domain.clock import FixedClock
from app.presentation import theme
from app.presentation.main_window import MainWindow
from tests.ui_data import populate
from datetime import datetime


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def win(qapp, tmp_path):
    clock = FixedClock(datetime(2026, 11, 2, 8, 0))
    ctx = AppContext(Paths(tmp_path / "d"), clock)
    populate(ctx, clock)
    theme.set_current("verde")
    w = MainWindow(ctx, qapp)
    w.show()
    qapp.processEvents()
    yield w
    qapp.processEvents()
    w._closing = True
    ctx.shutdown()
    w.close()
    w.deleteLater()
    qapp.sendPostedEvents(None, 0)
    qapp.processEvents()


@pytest.fixture
def empty_win(qapp, tmp_path):
    ctx = AppContext(Paths(tmp_path / "e"), FixedClock(datetime(2026, 12, 7, 9, 0)))
    theme.set_current("verde")
    w = MainWindow(ctx, qapp)
    w.show()
    qapp.processEvents()
    yield w
    qapp.processEvents()
    w._closing = True
    ctx.shutdown()
    w.close()
    w.deleteLater()
    qapp.sendPostedEvents(None, 0)
    qapp.processEvents()


EXPECTED = ["dashboard", "estudos", "historico", "projetos", "calendario", "metas", "planejamento", "avaliacoes",
            "indice", "cursos", "disciplinas", "boletins", "relatorios", "configuracoes"]


def test_menu_has_all_required_entries_and_opens_on_dashboard(win):
    assert list(win.pages) == EXPECTED
    assert win.current_key == "dashboard"
    assert win.stack.currentWidget() is win.pages["dashboard"]
    assert set(win.nav_buttons) == set(EXPECTED)


@pytest.mark.parametrize("theme_key", ["verde", "azul"])
def test_every_page_renders_with_real_data_in_both_themes(win, qapp, theme_key):
    win.set_theme(theme_key)
    for key in EXPECTED:
        win.navigate(key, animate=False)
        qapp.processEvents()
        assert win.stack.currentWidget() is win.pages[key]
        assert win.grab().width() > 0


def test_every_page_renders_on_empty_database(empty_win, qapp):
    for key in EXPECTED:
        empty_win.navigate(key, animate=False)
        qapp.processEvents()


def test_no_button_without_action(win, qapp):
    """Todo QPushButton das telas (e do menu) precisa ter um slot conectado a clicked."""
    dead = []
    for key in EXPECTED:
        win.navigate(key, animate=False)
        qapp.processEvents()
        for b in win.pages[key].findChildren(QPushButton):
            if b.property("nav") or b.parent() is None:
                continue
            if b.receivers("2clicked(bool)") == 0 and not b.isCheckable():
                dead.append((key, b.text()))
    for k, b in win.nav_buttons.items():
        if b.receivers("2clicked(bool)") == 0:
            dead.append(("menu", k))
    assert dead == [], dead


def test_dashboard_shows_real_numbers(win):
    win.navigate("dashboard", animate=False)
    page = win.pages["dashboard"]
    d = win.ctx.dashboard.load(with_messages=False)
    assert d.studied_month > 0 and d.monthly is not None
    assert page.t_month.value.text() not in ("—", "0min")
    assert page.t_goal.value.text() == "40h00"


def test_auto_refresh_after_service_change(win, qapp):
    win.navigate("metas", animate=False)
    page = win.pages["metas"]
    before = page.dtable.rowCount()
    win.ctx.goals.create_exception(win.ctx.clock.today(), 90)
    qapp.processEvents()
    qapp.processEvents()
    assert page.dtable.rowCount() == before + 1
    # calendário (outra tela) fica marcada e atualiza ao abrir
    cal = win.pages["calendario"]
    win.navigate("calendario", animate=False)
    qapp.processEvents()
    assert any("1h30" in b.text() for b in cal.findChildren(QPushButton))


def test_theme_switch_changes_colors_and_not_persisted(win, qapp):
    assert theme.current().key == "verde"
    win.set_theme("azul")
    qapp.processEvents()
    assert theme.current().key == "azul"
    assert theme.BLUE.bg in win.app.styleSheet()
    assert "theme" not in win.ctx.settings.all()


def test_font_and_scale_applied(win, qapp):
    win.ctx.settings.set_many({"font_size": 14, "ui_scale": 150})
    qapp.processEvents()
    assert "font-size: 21.0pt" in win.app.styleSheet()


def test_study_page_buttons_follow_session_state(win, qapp):
    win.navigate("estudos", animate=False)
    p = win.pages["estudos"]
    assert p.b_start.isEnabled() and not p.b_stop.isEnabled() and not p.b_cancel.isEnabled()
    p.on_start()
    qapp.processEvents()
    assert not p.b_start.isEnabled() and p.b_pause.isEnabled() and p.b_stop.isEnabled() and p.b_cancel.isEnabled()
    p.on_pause()
    qapp.processEvents()
    assert p.b_resume.isEnabled() and not p.b_resume.isHidden()
    p.on_resume()
    win.ctx.study.cancel()
    qapp.processEvents()
    assert p.b_start.isEnabled()


def test_mini_timer_in_sidebar_follows_session(win, qapp):
    assert win.mini.isHidden()
    win.ctx.study.start()
    qapp.processEvents()
    win._update_mini_timer()
    assert not win.mini.isHidden() and "00:00" in win.mini.text()
    win.ctx.study.cancel()
    qapp.processEvents()
    assert win.mini.isHidden()


def test_planning_page_blocks_new_objective_in_mandatory_mode_but_not_completion(win, qapp):
    ctx = win.ctx
    plan = ctx.planning.active_plan()
    ctx.planning.update_objective  # existe
    # finaliza o plano de dezembro e cria um obrigatório
    for o in ctx.planning.objectives(plan.id):
        ctx.planning.complete_objective(o.id)
    ctx.planning.finalize_plan(plan.id)
    mp = ctx.planning.create_plan("Obrig", "", ctx.clock.today(), ctx.clock.today().replace(day=28), __import__("app.domain.models", fromlist=["PlanMode"]).PlanMode.OBRIGATORIO)
    a = ctx.planning.create_objective(mp.id, "Livre", weight=30)
    ctx.planning.create_objective(mp.id, "Obrigatório", weight=70, mandatory=True)
    win.navigate("planejamento", animate=False)
    page = win.pages["planejamento"]
    qapp.processEvents()
    assert not page.b_new.isEnabled() and page.b_done.isEnabled() and not page.i_block.isHidden()
    ctx.planning.complete_objective(a.id)                       # existente continua concluível
    assert ctx.planning.get_objective(a.id).completed


def test_closed_evaluation_visible_and_immutable_in_ui(win, qapp):
    win.navigate("avaliacoes", animate=False)
    p = win.pages["avaliacoes"]
    p.year.setValue(2026)
    p.month.setCurrentIndex(10)                                # novembro
    qapp.processEvents()
    assert "Encerrada" in p.state_badge.text() and not p.b_close.isEnabled()
    assert p.ctable.rowCount() == 5
    win.navigate("indice", animate=False)
    a = win.pages["indice"]
    assert a.t_avg.value.text() != "—" and a.t_n.value.text() == "1"


def test_reports_page_generates_and_exports(win, qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    win.navigate("relatorios", animate=False)
    p = win.pages["relatorios"]
    for i in range(p.kind.count()):
        p.kind.setCurrentIndex(i)
        qapp.processEvents()
        rep = p.generate(quiet=True)
        assert rep is not None and p.view.toPlainText().strip()
    target = tmp_path / "saida"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    monkeypatch.setattr("app.presentation.pages.reports.QDesktopServices.openUrl", lambda *_: True)
    p.kind.setCurrentIndex(0)
    p.export("pdf")
    p.export("xlsx")
    assert (tmp_path / "saida.pdf").exists() and (tmp_path / "saida.xlsx").exists()


def test_settings_page_shows_backup_state_and_no_manual_backup_button(win, qapp):
    win.navigate("configuracoes", animate=False)
    p = win.pages["configuracoes"]
    texts = [b.text().lower() for b in p.findChildren(QPushButton)]
    assert not any("fazer backup" in t or "backup agora" in t or "criar backup" in t for t in texts)
    assert p.b_table.rowCount() >= 1
    assert "pasta" in " ".join(texts) and p.b_state.text()


def test_closing_window_with_running_session_saves_paused(win, qapp, monkeypatch):
    from app.presentation import main_window
    win.ctx.study.start()
    monkeypatch.setattr(main_window, "confirm", lambda *a, **k: True)
    win.close()
    assert win._closing
    from app.config import Paths
    ctx2 = AppContext(win.ctx.paths, win.ctx.clock)
    cur = ctx2.study.current()
    assert cur is not None and cur.state.value == "paused"
    ctx2.db.close()
