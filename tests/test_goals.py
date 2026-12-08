import sqlite3
from datetime import date, datetime, timedelta

import pytest

from app.domain.errors import BusinessRuleError, NotFoundError, ValidationError
from app.domain.models import DayGoalStatus, GoalStatus

MON = date(2026, 12, 7)


def test_recurring_goal_per_weekday(ctx):
    ctx.goals.create_recurring([0, 1, 2, 3, 4], 120)
    ctx.goals.create_recurring([5, 6], 600)
    assert ctx.goals.target_seconds_for(date(2026, 12, 7)) == 2 * 3600     # segunda
    assert ctx.goals.target_seconds_for(date(2026, 12, 12)) == 10 * 3600   # sábado
    assert ctx.goals.target_seconds_for(date(2026, 12, 13)) == 10 * 3600   # domingo


def test_no_goal_before_start_and_neutral_day(ctx):
    ctx.goals.create_recurring(2, 60, start_date=date(2026, 12, 9))        # quarta
    assert ctx.goals.target_seconds_for(date(2026, 12, 2)) is None         # quarta anterior ao início
    assert ctx.goals.day_status(date(2026, 12, 2)) == DayGoalStatus.SEM_META
    assert ctx.goals.target_seconds_for(date(2026, 12, 16)) == 3600


def test_exception_overrides_recurring_for_that_date_only(ctx):
    ctx.goals.create_recurring(0, 120)
    ctx.goals.create_exception(date(2026, 12, 14), 240)
    assert ctx.goals.target_seconds_for(date(2026, 12, 7)) == 2 * 3600
    assert ctx.goals.target_seconds_for(date(2026, 12, 14)) == 4 * 3600
    assert ctx.goals.target_seconds_for(date(2026, 12, 21)) == 2 * 3600


def test_exception_on_day_without_recurring(ctx):
    ctx.goals.create_exception(date(2026, 12, 9), 90)
    assert ctx.goals.target_seconds_for(date(2026, 12, 9)) == 5400


def test_duplicates_rejected(ctx):
    ctx.goals.create_recurring(0, 60)
    with pytest.raises(BusinessRuleError):
        ctx.goals.create_recurring(0, 90)
    ctx.goals.create_exception(date(2026, 12, 9), 60)
    with pytest.raises(BusinessRuleError):
        ctx.goals.create_exception(date(2026, 12, 9), 90)


def test_validation(ctx):
    for bad in (0, -5, 24 * 60 + 1):
        with pytest.raises(ValidationError):
            ctx.goals.create_recurring(0, bad)
    with pytest.raises(ValidationError):
        ctx.goals.create_exception(date(2026, 12, 1), 60)       # passado
    with pytest.raises(ValidationError):
        ctx.goals.create_recurring([], 60)


def test_met_and_missed(ctx, clock, study):
    ctx.goals.create_recurring(0, 120)
    study(60)                                                    # 1h de 2h
    assert ctx.goals.day_status(MON) == DayGoalStatus.EM_ANDAMENTO
    study(60)
    assert ctx.goals.day_status(MON) == DayGoalStatus.CUMPRIDA
    clock.advance(days=1)
    assert ctx.goals.day_status(MON) == DayGoalStatus.CUMPRIDA


def test_missed_goal_is_not_compensated_by_next_day(ctx, clock, study):
    ctx.goals.create_recurring([0, 1], 120)
    study(60)                                                    # segunda: 1h de 2h
    clock.set(datetime(2026, 12, 8, 9, 0))
    study(300)                                                   # terça: 5h
    clock.set(datetime(2026, 12, 9, 9, 0))
    assert ctx.goals.day_status(MON) == DayGoalStatus.NAO_CUMPRIDA   # sem compensação
    assert ctx.goals.day_status(date(2026, 12, 8)) == DayGoalStatus.CUMPRIDA


def test_future_day_status(ctx):
    ctx.goals.create_recurring(2, 60)
    assert ctx.goals.day_status(date(2026, 12, 9)) == DayGoalStatus.FUTURA


def test_daily_goals_are_immutable_in_database(ctx):
    g = ctx.goals.create_recurring(0, 60)[0]
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("UPDATE daily_goals SET target_minutes = 999 WHERE id = ?", (g.id,))
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("UPDATE daily_goals SET weekday = 3 WHERE id = ?", (g.id,))
    m = ctx.goals.create_monthly(2026, 12, 1800)
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("UPDATE monthly_goals SET target_minutes = 1 WHERE id = ?", (m.id,))


def test_service_has_no_edit_operation(ctx):
    assert not any(n.startswith("update") for n in dir(ctx.goals))


def test_complete_and_delete_recurring(ctx, clock):
    g = ctx.goals.create_recurring(0, 120)[0]
    clock.set(datetime(2026, 12, 14, 9, 0))
    done = ctx.goals.complete_daily(g.id)
    assert done.status == GoalStatus.CONCLUIDA and done.end_date == date(2026, 12, 14)
    # a meta vale até o dia da conclusão, depois deixa de valer
    assert ctx.goals.target_seconds_for(date(2026, 12, 14)) == 7200
    assert ctx.goals.target_seconds_for(date(2026, 12, 21)) is None
    with pytest.raises(BusinessRuleError):
        ctx.goals.complete_daily(g.id)
    # concluída libera nova meta para o mesmo dia
    ctx.goals.create_recurring(0, 30, start_date=date(2026, 12, 21))
    assert ctx.goals.target_seconds_for(date(2026, 12, 21)) == 1800
    ctx.goals.delete_daily(g.id)
    with pytest.raises(NotFoundError):
        ctx.goals.get_daily(g.id)


def test_delete_then_recreate_is_the_way_to_correct(ctx):
    g = ctx.goals.create_recurring(0, 60)[0]
    ctx.goals.delete_daily(g.id)
    ctx.goals.create_recurring(0, 90)
    assert ctx.goals.target_seconds_for(MON) == 5400


# ---------------------------------------------------------------- mensais
def test_monthly_goal_progress(ctx, clock, study):
    ctx.goals.create_monthly(2026, 12, 30 * 60)                  # 30 h
    study(120)
    p = ctx.goals.monthly_progress(2026, 12)
    assert p.target_seconds == 30 * 3600 and p.studied_seconds == 2 * 3600
    assert p.remaining_seconds == 28 * 3600
    assert round(p.percent, 2) == 6.67
    assert p.days_left == 25                                     # 7..31 dez, inclusive
    assert round(p.required_daily_seconds) == round(28 * 3600 / 25)


def test_monthly_goal_complete_and_over_100(ctx, study):
    ctx.goals.create_monthly(2026, 12, 60)
    study(90)
    p = ctx.goals.monthly_progress(2026, 12)
    assert p.completed and p.remaining_seconds == 0 and p.percent > 100 and p.required_daily_seconds == 0


def test_monthly_independent_of_daily(ctx, study):
    ctx.goals.create_monthly(2026, 12, 600)
    ctx.goals.create_recurring(list(range(7)), 600)              # soma diária >> mensal, sem conflito
    study(30)
    assert ctx.goals.monthly_progress(2026, 12).studied_seconds == 1800
    assert ctx.goals.target_seconds_for(MON) == 36000


def test_monthly_rules(ctx):
    ctx.goals.create_monthly(2026, 12, 600)
    with pytest.raises(BusinessRuleError):
        ctx.goals.create_monthly(2026, 12, 900)
    with pytest.raises(ValidationError):
        ctx.goals.create_monthly(2026, 11, 600)                  # mês passado
    with pytest.raises(ValidationError):
        ctx.goals.create_monthly(2027, 13, 600)
    g = ctx.goals.list_monthly()[0]
    ctx.goals.complete_monthly(g.id)
    with pytest.raises(BusinessRuleError):
        ctx.goals.complete_monthly(g.id)
    ctx.goals.delete_monthly(g.id)
    assert ctx.goals.list_monthly() == []


def test_monthly_none_without_goal(ctx):
    assert ctx.goals.monthly_progress(2026, 12) is None


def test_calendar_colors_and_refresh(ctx, clock, study):
    ctx.goals.create_recurring([0, 1], 60)
    study(60)                                                    # segunda cumprida
    clock.set(datetime(2026, 12, 9, 9, 0))
    cells = {c.day: c for c in ctx.calendar.month(2026, 12)}
    assert cells[date(2026, 12, 7)].status == DayGoalStatus.CUMPRIDA          # verde
    assert cells[date(2026, 12, 8)].status == DayGoalStatus.NAO_CUMPRIDA      # vermelho
    assert cells[date(2026, 12, 9)].status == DayGoalStatus.SEM_META          # neutro
    assert cells[date(2026, 12, 14)].status == DayGoalStatus.FUTURA
    # atualização automática: estudar na terça passada não é possível, mas excluir a meta muda a cor
    g = [g for g in ctx.goals.list_daily() if g.weekday == 1][0]
    ctx.goals.delete_daily(g.id)
    cells = {c.day: c for c in ctx.calendar.month(2026, 12)}
    assert cells[date(2026, 12, 8)].status == DayGoalStatus.SEM_META


def test_calendar_day_detail_has_everything(ctx, clock, study):
    p = ctx.projects.create_project("Proj", "", date(2026, 12, 1), due_date=MON)
    req = ctx.projects.create_requirement(p.id, "Req", due_date=MON)
    plan = ctx.planning.create_plan("Semana", "", MON, date(2026, 12, 13))
    ctx.planning.create_objective(plan.id, "Obj", weight=100, deadline=MON)
    ctx.goals.create_recurring(0, 60)
    study(30, "Estudo A")
    det = ctx.calendar.day_detail(MON)
    assert [e.title for e in det.entries] == ["Estudo A"]
    assert det.studied_seconds == 1800 and det.target_seconds == 3600
    assert det.status == DayGoalStatus.EM_ANDAMENTO
    assert len(det.objectives) == 1 and len(det.projects) == 1 and len(det.requirements) == 1
    cell = ctx.calendar.month(2026, 12)[6]
    assert cell.deadlines == 3


def test_calendar_week_and_navigation(ctx):
    week = ctx.calendar.week(date(2026, 12, 9))
    assert [c.day for c in week][0] == MON and len(week) == 7
    grid = ctx.calendar.month_grid(2026, 12)
    assert all(len(r) == 7 for r in grid)
    assert ctx.calendar.month(2030, 2)                          # navegação livre por anos
