import sqlite3
from datetime import date, datetime, timedelta

import pytest

from app.domain import evaluation as ev
from app.domain.errors import BusinessRuleError, EvaluationNotAvailableError, ValidationError


def day(d, target, studied):
    return ev.DayRecord(date(2026, 11, d), target, studied)


def mk(days=(), goal=None, studied=0, objs=(), final=True):
    return ev.MonthInput(2026, 11, date(2026, 11, 30), final, list(days), goal, studied, list(objs))


def obj(i, w, completed, late=False):
    return ev.ObjectiveRecord(i, f"o{i}", w, date(2026, 11, 20), completed,
                              date(2026, 11, 21) if completed else None, late)


# ------------------------------------------------------------ fórmula pura
def test_score_between_0_and_100_extremes():
    perfect = mk([day(d, 3600, 3600) for d in range(1, 31)], 600, 900, [obj(1, 100, True)])
    worst = mk([day(d, 3600, 0) for d in range(1, 31)], 600, 0, [obj(1, 100, False)])
    assert ev.evaluate(perfect).score == 100.0
    assert ev.evaluate(worst).score == 0.0


def test_no_data_is_not_zero():
    r = ev.evaluate(mk([day(d, None, 0) for d in range(1, 31)]))
    assert r.score is None and r.classification is None and not r.evaluable


def test_weights_change_the_score():
    inp = mk([day(1, 3600, 3600), day(2, 3600, 0)], 100, 100)     # diárias 50%, mensal 100%
    base = {"daily_goals": 50, "monthly_goal": 50, "objectives": 0, "punctuality": 0, "regularity": 0}
    assert ev.evaluate(inp, base).score == 75.0
    only_daily = dict(base, daily_goals=100, monthly_goal=0)
    assert ev.evaluate(inp, only_daily).score == 50.0
    only_monthly = dict(base, daily_goals=0, monthly_goal=100)
    assert ev.evaluate(inp, only_monthly).score == 100.0


def test_inapplicable_criteria_are_renormalized_not_zeroed():
    inp = mk([day(d, 3600, 3600) for d in range(1, 31)])           # só metas diárias, todas cumpridas
    r = ev.evaluate(inp)
    assert r.score == 100.0
    by = {c.key: c for c in r.criteria}
    assert by["daily_goals"].applicable and not by["monthly_goal"].applicable and not by["objectives"].applicable


def test_daily_goal_not_compensated_inside_formula():
    inp = mk([day(1, 7200, 3600), day(2, 7200, 18000)])             # 1h de 2h, depois 5h
    c = ev.calc_daily_goals(inp)
    assert c.score == 0.5 and c.detail["missed"] == 1


def test_objectives_weighted():
    inp = mk(objs=[obj(1, 70, True), obj(2, 30, False)])
    assert ev.calc_objectives(inp).score == 0.7


def test_punctuality_only_measures_delay_not_missing_objectives():
    inp = mk(objs=[obj(1, 50, True, late=True), obj(2, 30, True), obj(3, 20, False)])
    assert ev.calc_punctuality(inp).score == pytest.approx(30 / 80)
    assert ev.calc_objectives(inp).score == pytest.approx(0.8)


def test_no_double_penalty_between_regularity_and_daily_goals():
    # 6 dias sem estudar, todos com meta (já penalizados em daily_goals): regularidade não pune de novo
    days = [day(d, 3600, 0) for d in range(1, 7)]
    assert not ev.calc_regularity(mk(days)).applicable
    # mês inteiro sem estudar e com metas: nota 0 (e não uma nota "de graça" por regularidade)
    worst = mk([day(d, 3600, 0) for d in range(1, 31)])
    assert ev.evaluate(worst).score == 0.0
    # metas não cumpridas + dias bons sem meta: a regularidade só olha os dias sem meta
    mixed = [day(1, 3600, 0), day(2, 3600, 0), day(3, 3600, 0), day(4, None, 100), day(5, None, 100)]
    assert ev.calc_regularity(mk(mixed)).score == 1.0
    # 6 dias sem estudar e SEM meta: só a regularidade pune (4 dias além da tolerância de 2)
    days = [day(d, None, 0) for d in range(1, 7)]
    assert ev.calc_regularity(mk(days)).score == pytest.approx(1 - 4 / 6)


def test_regularity_tolerates_short_breaks():
    days = [day(1, None, 100), day(2, None, 0), day(3, None, 0), day(4, None, 100)]
    assert ev.calc_regularity(mk(days)).score == 1.0


def test_regularity_not_used_alone_without_goals_or_objectives():
    days = [day(d, None, 0) for d in range(1, 31)]
    assert not ev.evaluate(mk(days)).evaluable


def test_regularity_ignores_days_before_first_use():
    days = [day(d, None, 0) for d in range(1, 11)] + [day(d, None, 3600) for d in range(11, 16)]
    inp = ev.MonthInput(2026, 11, date(2026, 11, 15), True, days, None, 0, [], tracking_start=date(2026, 11, 11))
    assert ev.calc_regularity(inp).score == 1.0
    inp0 = ev.MonthInput(2026, 11, date(2026, 11, 15), True, days, None, 0, [], tracking_start=None)
    assert ev.calc_regularity(inp0).score < 1.0


def test_classification_bands():
    for score, label in [(100, "Excelente"), (90, "Excelente"), (89.99, "Bom"), (75, "Bom"),
                         (74.99, "Atenção"), (50, "Atenção"), (49.99, "Ruim"), (0, "Ruim")]:
        assert ev.classify(score) == label
    assert ev.classify(None) is None


def test_goal_reached_badge():
    r = ev.evaluate(mk([day(1, 3600, 3600)], goal=600, studied=900))
    assert r.monthly_goal_completed and "Meta concluída" in r.display_label
    r = ev.evaluate(mk([day(1, 3600, 3600)], goal=600, studied=100))
    assert not r.monthly_goal_completed


def test_weights_normalization_and_validation(ctx):
    assert ev.normalize_weights({"daily_goals": "abc"})["daily_goals"] == ev.DEFAULT_WEIGHTS["daily_goals"]
    with pytest.raises(ValidationError):
        ctx.settings.set("eval_weights", {k: 0 for k in ev.CRITERIA_ORDER})
    with pytest.raises(ValidationError):
        ctx.settings.set("eval_weights", {"daily_goals": -5})


def test_formula_is_replaceable():
    class Always42:
        version = "teste"

        def evaluate(self, inp, weights=None):
            return ev.EvaluationResult(42.0, ev.classify(42.0), False, [], {}, True, "teste")
    assert ev.evaluate(mk(), formula=Always42()).score == 42.0


# --------------------------------------------------------------- índice anual
def test_annual_index_simple_average_ignores_missing_months():
    idx = ev.annual_index({1: 80.0, 3: 60.0, 7: 100.0})
    assert idx.average == 80.0                      # (80+60+100)/3, meses sem avaliação não viram zero
    assert idx.best == (7, 100.0) and idx.worst == (3, 60.0)
    assert list(idx.months) == [1, 3, 7]
    empty = ev.annual_index({})
    assert empty.average is None and empty.best is None


def test_annual_index_ties_are_deterministic():
    idx = ev.annual_index({2: 70.0, 5: 70.0})
    assert idx.best == (2, 70.0) and idx.worst == (2, 70.0)


# ----------------------------------------------------- serviço (integração)
def _november(ctx, clock, study):
    """Cria um novembro realista e deixa o relógio em 02/12."""
    clock.set(datetime(2026, 11, 1, 9, 0))
    ctx.goals.create_recurring([0, 1, 2, 3, 4, 5, 6], 60)
    ctx.goals.create_monthly(2026, 11, 600)
    plan = ctx.planning.create_plan("Nov", "", date(2026, 11, 1), date(2026, 11, 30))
    ctx.planning.create_objective(plan.id, "A", weight=60, deadline=date(2026, 11, 10))
    ctx.planning.create_objective(plan.id, "B", weight=40, deadline=date(2026, 11, 20))
    for d in range(1, 31):
        clock.set(datetime(2026, 11, d, 9, 0))
        if d % 2 == 1:
            study(60)                                # metade dos dias cumpre
        if d == 8:
            ctx.planning.complete_objective(ctx.planning.objectives(plan.id)[0].id)
    clock.set(datetime(2026, 12, 2, 9, 0))


def test_close_month_snapshot_and_immutability(ctx, clock, study):
    _november(ctx, clock, study)
    rec = ctx.evaluation.close_month(2026, 11)
    assert 0 <= rec.score <= 100 and rec.classification
    assert rec.data["weights"] and rec.data["input"]["days"] and rec.data["formula_version"] == ev.FORMULA_VERSION
    assert [c["key"] for c in rec.criteria] == ev.CRITERIA_ORDER
    # não pode fechar duas vezes, nem alterar/excluir direto no banco
    with pytest.raises(BusinessRuleError):
        ctx.evaluation.close_month(2026, 11)
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("UPDATE monthly_evaluations SET score = 100 WHERE year = 2026")
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("DELETE FROM monthly_evaluations")


def test_closed_evaluation_keeps_score_when_old_records_change(ctx, clock, study):
    _november(ctx, clock, study)
    from app.application.study_service import StudyForm
    rec = ctx.evaluation.close_month(2026, 11)
    # editar registros antigos, mudar pesos e excluir metas NÃO altera a avaliação encerrada
    e = ctx.study.history("mes", date(2026, 11, 1)).entries[0]
    ctx.study.update_entry(e.id, StudyForm("editado", e.category_id))
    ctx.settings.set("eval_weights", {"daily_goals": 100, "monthly_goal": 0, "objectives": 0,
                                      "punctuality": 0, "regularity": 0})
    for g in ctx.goals.list_daily():
        ctx.goals.delete_daily(g.id)
    again = ctx.evaluation.get_closed(2026, 11)
    assert again.score == rec.score and again.criteria == rec.criteria and again.data == rec.data
    assert ctx.evaluation.close_due_months() == []                     # não recalcula meses fechados


def test_cannot_close_current_or_unevaluable_month(ctx, clock, study):
    ctx.goals.create_recurring(0, 60)
    with pytest.raises(BusinessRuleError):
        ctx.evaluation.close_month(2026, 12)                          # mês em curso
    with pytest.raises(EvaluationNotAvailableError):
        ctx.evaluation.close_month(2026, 10)                          # nada a avaliar


def test_preview_for_current_month_excludes_unfinished_today(ctx, clock, study):
    ctx.goals.create_recurring(list(range(7)), 60)                    # hoje segunda 07/12
    prev = ctx.evaluation.preview(2026, 12)
    assert not prev.evaluable                                         # só "hoje", ainda em andamento
    study(60)
    assert ctx.evaluation.preview(2026, 12).score == 100.0            # meta de hoje já cumprida


def test_auto_close_due_months_on_startup(ctx, clock, study):
    _november(ctx, clock, study)
    rep = ctx.startup()
    assert rep.closed_months == 1
    assert ctx.evaluation.get_closed(2026, 11) is not None
    assert ctx.evaluation.get_closed(2026, 12) is None


def test_service_annual_index(ctx, clock, study):
    _november(ctx, clock, study)
    ctx.evaluation.close_month(2026, 11)
    idx = ctx.evaluation.annual_index(2026)
    assert list(idx.months) == [11] and idx.average == idx.months[11]
    assert ctx.evaluation.annual_index(2025).average is None
    assert 2026 in ctx.evaluation.years_available()


def test_evaluation_ignores_academic_grades(ctx, clock, study):
    _november(ctx, clock, study)
    before = ctx.evaluation.preview(2026, 11).score
    d = ctx.academic.create_discipline("Mat")
    ctx.academic.create_grade(0, d.id)
    ctx.academic.create_grade(10, d.id)
    assert ctx.evaluation.preview(2026, 11).score == before
