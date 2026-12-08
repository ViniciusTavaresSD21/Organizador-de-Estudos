import sqlite3
from datetime import date, datetime, timedelta

import pytest

from app.application.study_service import StudyForm
from app.config import Paths
from app.application.context import AppContext
from app.domain import timer
from app.domain.errors import (ActiveSessionExistsError, BusinessRuleError, InvalidSessionStateError,
                               NoActiveSessionError, ValidationError)
from app.domain.models import SessionState


def test_start_pause_resume_stop_counts_only_running_time(ctx, clock, category):
    ctx.study.start()
    clock.advance(minutes=30)
    ctx.study.pause()
    clock.advance(minutes=45)                    # pausado: não conta
    ctx.study.resume()
    clock.advance(minutes=15)
    view = ctx.study.stop()
    assert view.state == SessionState.FINISHING
    assert view.elapsed_seconds == 45 * 60
    clock.advance(minutes=20)                    # tempo no formulário: congelado
    assert ctx.study.current().elapsed_seconds == 45 * 60
    entry = ctx.study.save(StudyForm("Python", category.id, "desc", "listas"))
    assert entry.duration_seconds == 45 * 60
    assert ctx.study.current() is None
    assert entry.started_at == datetime(2026, 12, 7, 9, 0)


def test_elapsed_while_running(ctx, clock):
    ctx.study.start()
    clock.advance(seconds=90)
    assert ctx.study.current().elapsed_seconds == 90


def test_cancel_discards_without_saving(ctx, clock):
    ctx.study.start()
    clock.advance(minutes=10)
    ctx.study.cancel()
    assert ctx.study.current() is None
    assert ctx.study.repo.count_entries() == 0


def test_cancel_without_session_fails(ctx):
    with pytest.raises(NoActiveSessionError):
        ctx.study.cancel()


def test_only_one_active_session(ctx):
    ctx.study.start()
    with pytest.raises(ActiveSessionExistsError):
        ctx.study.start()


def test_database_itself_rejects_second_active_session(ctx):
    ctx.study.start()
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("INSERT INTO active_session (id, state, started_at, accumulated_seconds, heartbeat_at) "
                       "VALUES (2, 'paused', 'x', 0, 'x')")


def test_invalid_transitions(ctx):
    ctx.study.start()
    with pytest.raises(InvalidSessionStateError):
        ctx.study.resume()                       # já está rodando
    ctx.study.pause()
    with pytest.raises(InvalidSessionStateError):
        ctx.study.pause()


def test_save_requires_title_and_stop_first(ctx, clock, category):
    ctx.study.start()
    clock.advance(minutes=5)
    with pytest.raises(InvalidSessionStateError):
        ctx.study.save(StudyForm("x", category.id))
    ctx.study.stop()
    with pytest.raises(ValidationError):
        ctx.study.save(StudyForm("   ", category.id))
    with pytest.raises(ValidationError):
        ctx.study.save(StudyForm("ok", 9999))
    assert ctx.study.current() is not None       # nada foi perdido


def test_discard_finished_session(ctx, clock):
    ctx.study.start()
    clock.advance(minutes=5)
    ctx.study.stop()
    ctx.study.discard_finished()
    assert ctx.study.current() is None and ctx.study.repo.count_entries() == 0


def test_form_closed_without_choice_returns_to_paused_keeping_time(ctx, clock):
    ctx.study.start()
    clock.advance(minutes=12)
    ctx.study.stop()
    view = ctx.study.reopen_after_form()
    assert view.state == SessionState.PAUSED and view.elapsed_seconds == 12 * 60


def test_close_app_pauses_and_does_not_count_closed_time(tmp_path, clock, category):
    paths = Paths(tmp_path / "d")
    c1 = AppContext(paths, clock)
    c1.study.start()
    clock.advance(minutes=20)
    c1.shutdown()                                 # fechou o programa
    clock.advance(hours=5)                        # programa fechado
    c2 = AppContext(paths, clock)
    rep = c2.startup()
    assert rep.recovered_session
    cur = c2.study.current()
    assert cur.state == SessionState.PAUSED and cur.elapsed_seconds == 20 * 60
    c2.study.resume()
    clock.advance(minutes=10)
    c2.study.stop()
    entry = c2.study.save(StudyForm("x", c2.study.list_categories()[0].id))
    assert entry.duration_seconds == 30 * 60
    c2.db.close()


def test_unexpected_exit_counts_only_until_last_heartbeat(tmp_path, clock):
    paths = Paths(tmp_path / "d")
    c1 = AppContext(paths, clock)
    c1.study.start()
    for _ in range(10):                           # a interface bate a cada poucos segundos
        clock.advance(minutes=1)
        c1.study.heartbeat()                      # último sinal de vida: 10 min
    clock.advance(hours=3)                        # crash: ninguém atualizou
    c1.db.close()                                 # (sem on_app_closing)
    c2 = AppContext(paths, clock)
    c2.study.recover_on_startup()
    cur = c2.study.current()
    assert cur.state == SessionState.PAUSED and cur.elapsed_seconds == 10 * 60
    c2.db.close()


def test_heartbeat_detects_sleep_and_pauses(ctx, clock):
    ctx.study.start()
    for _ in range(5):
        clock.advance(minutes=1)
        ctx.study.heartbeat()
    clock.advance(hours=2)                        # computador suspenso
    assert ctx.study.heartbeat() == "auto_paused"
    cur = ctx.study.current()
    assert cur.state == SessionState.PAUSED and cur.elapsed_seconds == 5 * 60


def test_pure_timer_functions():
    t0 = datetime(2026, 1, 1, 10, 0)
    s = timer.new_session(t0)
    s = timer.pause(s, t0 + timedelta(seconds=100))
    assert s.accumulated_seconds == 100
    assert timer.elapsed(s, t0 + timedelta(days=1)) == 100


# ------------------------------------------------------------------ histórico
def test_entry_time_and_duration_are_immutable_in_database(ctx, study):
    e = study(30)
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("UPDATE study_entries SET duration_seconds = 99999 WHERE id = ?", (e.id,))
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("UPDATE study_entries SET started_at = '2000-01-01 00:00:00' WHERE id = ?", (e.id,))


def test_entries_cannot_be_deleted(ctx, study):
    study(30)
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("DELETE FROM study_entries")


def test_edit_only_textual_info(ctx, study, category):
    e = study(30, title="antigo")
    cat2 = ctx.study.create_category("Nova")
    upd = ctx.study.update_entry(e.id, StudyForm("novo", cat2.id, "d", "c"))
    assert upd.title == "novo" and upd.category_id == cat2.id
    assert upd.duration_seconds == e.duration_seconds and upd.started_at == e.started_at


def test_history_filters_by_period_category_project_discipline(ctx, clock, study, category):
    p = ctx.projects.create_project("Proj", "", date(2026, 12, 1))
    disc = ctx.academic.create_discipline("Cálculo")
    cat2 = ctx.study.create_category("Outra")
    study(60, "a", project_id=p.id)
    clock.advance(days=1)
    study(30, "b", discipline_id=disc.id)
    clock.advance(days=1)
    study(15, "c", category_id=cat2.id)
    ref = date(2026, 12, 8)
    assert len(ctx.study.history("dia", ref).entries) == 1
    assert ctx.study.history("semana", ref).total_seconds == 105 * 60
    assert len(ctx.study.history("mes", ref).entries) == 3
    assert len(ctx.study.history("ano", ref).entries) == 3
    assert len(ctx.study.history("mes", ref, project_id=p.id).entries) == 1
    assert len(ctx.study.history("mes", ref, discipline_id=disc.id).entries) == 1
    assert len(ctx.study.history("mes", ref, category_id=cat2.id).entries) == 1
    assert len(ctx.study.history("mes", date(2026, 11, 1)).entries) == 0


def test_categories_default_custom_and_stats(ctx, study, clock):
    defaults = ctx.study.list_categories()
    assert any(c.is_default for c in defaults)
    c = ctx.study.create_category("Xadrez")
    with pytest.raises(ValidationError):
        ctx.study.create_category("xadrez")        # duplicada (sem diferenciar maiúsculas)
    study(60, category_id=c.id)
    stats = ctx.study.category_stats("mes", date(2026, 12, 7))
    assert stats[0][1] == "Xadrez" and stats[0][2] == 3600
    with pytest.raises(BusinessRuleError):
        ctx.study.delete_category(c.id)            # em uso
    with pytest.raises(BusinessRuleError):
        ctx.study.delete_category(defaults[0].id)  # pré-cadastrada
    c2 = ctx.study.create_category("Temp")
    ctx.study.delete_category(c2.id)


def test_study_date_uses_end_of_session(ctx, clock, category):
    clock.set(datetime(2026, 12, 7, 23, 30))
    ctx.study.start()
    clock.advance(hours=1)                         # termina 00:30 do dia 8
    ctx.study.stop()
    e = ctx.study.save(StudyForm("x", category.id))
    assert e.study_date == date(2026, 12, 8)
