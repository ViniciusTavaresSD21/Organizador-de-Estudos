import sqlite3
from datetime import date, datetime, timedelta

import pytest

from app.domain.errors import (BusinessRuleError, MandatoryObjectiveActiveError, NotFoundError, ValidationError,
                               WeightsSumError)
from app.domain.models import ObjectiveOutcome, PlanMode, PlanStatus

START, END = date(2026, 12, 7), date(2026, 12, 20)


@pytest.fixture
def plan(ctx):
    return ctx.planning.create_plan("Semana 1", "desc", START, END)


@pytest.fixture
def mplan(ctx):
    return ctx.planning.create_plan("Obrigatório", "", START, END, PlanMode.OBRIGATORIO)


def test_create_plan_with_custom_dates_not_forced_to_monday(ctx):
    p = ctx.planning.create_plan("Qui a Qua", "", date(2026, 12, 10), date(2026, 12, 16))   # quinta
    assert p.start_date.weekday() == 3 and p.status == PlanStatus.ATIVO


def test_only_one_active_plan(ctx, plan):
    with pytest.raises(BusinessRuleError):
        ctx.planning.create_plan("Outro", "", START, END)
    with pytest.raises(sqlite3.IntegrityError):                                    # garantido pelo banco
        ctx.db.execute("INSERT INTO weekly_plans (theme, start_date, end_date, mode, status, created_at) "
                       "VALUES ('x','2026-12-01','2026-12-02','flexivel','ativo','x')")


def test_plan_validation(ctx):
    with pytest.raises(ValidationError):
        ctx.planning.create_plan("", "", START, END)
    with pytest.raises(ValidationError):
        ctx.planning.create_plan("x", "", END, START)


def test_weights_must_sum_100_to_finalize(ctx, plan):
    ctx.planning.create_objective(plan.id, "A", weight=60)
    ctx.planning.create_objective(plan.id, "B", weight=30)
    with pytest.raises(WeightsSumError):
        ctx.planning.finalize_plan(plan.id)
    assert ctx.planning.weights_total(plan.id) == 90
    ctx.planning.create_objective(plan.id, "C", weight=10)
    assert ctx.planning.finalize_plan(plan.id).status == PlanStatus.FINALIZADO


def test_cannot_finalize_without_objectives(ctx, plan):
    with pytest.raises(WeightsSumError):
        ctx.planning.finalize_plan(plan.id)


def test_weights_cannot_exceed_100(ctx, plan):
    ctx.planning.create_objective(plan.id, "A", weight=80)
    with pytest.raises(ValidationError):
        ctx.planning.create_objective(plan.id, "B", weight=30)
    for bad in (0, -1, 101):
        with pytest.raises(ValidationError):
            ctx.planning.create_objective(plan.id, "x", weight=bad)


def test_decimal_weights_sum(ctx, plan):
    for i in range(3):
        ctx.planning.create_objective(plan.id, f"o{i}", weight=33.33)
    ctx.planning.create_objective(plan.id, "last", weight=0.01)
    ctx.planning.finalize_plan(plan.id)


def test_update_weight_respects_budget(ctx, plan):
    a = ctx.planning.create_objective(plan.id, "A", weight=50)
    ctx.planning.create_objective(plan.id, "B", weight=50)
    with pytest.raises(ValidationError):
        ctx.planning.update_objective(a.id, "A", "", 60)
    assert ctx.planning.update_objective(a.id, "A2", "x", 50).title == "A2"


def test_objective_is_binary_and_completes_on_time(ctx, plan, clock):
    o = ctx.planning.create_objective(plan.id, "A", weight=100, deadline=date(2026, 12, 10))
    assert o.status.value == "pendente"
    done = ctx.planning.complete_objective(o.id)
    assert done.completed and not done.completed_late and done.completed_at == clock.now()
    with pytest.raises(BusinessRuleError):
        ctx.planning.complete_objective(o.id)


def test_deadline_must_be_inside_plan_and_not_past(ctx, plan):
    with pytest.raises(ValidationError):
        ctx.planning.create_objective(plan.id, "x", weight=10, deadline=date(2026, 12, 25))
    with pytest.raises(ValidationError):
        ctx.planning.create_objective(plan.id, "x", weight=10, deadline=date(2026, 12, 6))


def test_overdue_pending_objective_is_closed_as_not_done(ctx, plan, clock):
    o = ctx.planning.create_objective(plan.id, "A", weight=100, deadline=date(2026, 12, 8))
    clock.set(datetime(2026, 12, 9, 9, 0))
    assert ctx.planning.expire_overdue() == 1
    obj = ctx.planning.get_objective(o.id)
    assert obj.closed_at is not None and not obj.completed
    st = ctx.planning.stats(plan.id)
    assert (st.not_done, st.pending, st.completed) == (1, 0, 0)
    assert ctx.planning.expire_overdue() == 0                                       # idempotente


def test_late_completion_keeps_delay_information(ctx, plan, clock):
    o = ctx.planning.create_objective(plan.id, "A", weight=100, deadline=date(2026, 12, 8))
    clock.set(datetime(2026, 12, 12, 9, 0))
    ctx.planning.expire_overdue()
    done = ctx.planning.complete_objective(o.id)                                    # concluir depois do prazo
    assert done.completed and done.completed_late
    st = ctx.planning.stats(plan.id)
    assert (st.late, st.on_time, st.not_done) == (1, 0, 0)
    assert st.punctuality_percent == 0.0 and st.completion_percent == 100.0


def test_closed_objective_not_reopened_or_deleted_and_deadline_frozen(ctx, plan, clock):
    o = ctx.planning.create_objective(plan.id, "A", weight=50, deadline=date(2026, 12, 8))
    ctx.planning.create_objective(plan.id, "B", weight=50)
    clock.set(datetime(2026, 12, 10, 9, 0))
    ctx.planning.expire_overdue()
    with pytest.raises(BusinessRuleError):
        ctx.planning.delete_objective(o.id)
    with pytest.raises(BusinessRuleError):
        ctx.planning.update_objective(o.id, "A", "", 50, date(2026, 12, 18))
    assert not hasattr(ctx.planning, "reopen_objective")


def test_weighted_stats(ctx, plan, clock):
    a = ctx.planning.create_objective(plan.id, "A", weight=70, deadline=date(2026, 12, 8))
    b = ctx.planning.create_objective(plan.id, "B", weight=30, deadline=date(2026, 12, 9))
    ctx.planning.complete_objective(a.id)
    clock.set(datetime(2026, 12, 10, 9, 0))
    ctx.planning.expire_overdue()
    st = ctx.planning.stats(plan.id)
    assert st.completion_percent == 70.0 and st.punctuality_percent == 100.0
    assert (st.completed, st.on_time, st.not_done) == (1, 1, 1)


def test_finalize_closes_pending_and_plan_becomes_read_only(ctx, plan):
    a = ctx.planning.create_objective(plan.id, "A", weight=100)
    ctx.planning.finalize_plan(plan.id)
    assert ctx.planning.get_objective(a.id).closed_at is not None
    with pytest.raises(BusinessRuleError):
        ctx.planning.create_objective(plan.id, "novo", weight=1)
    ctx.planning.create_plan("Próximo", "", START, END)                             # libera novo ativo
    assert len(ctx.planning.list_plans()) == 2                                      # histórico consultável


def test_delete_empty_plan_only(ctx, plan):
    o = ctx.planning.create_objective(plan.id, "A", weight=100)
    with pytest.raises(BusinessRuleError):
        ctx.planning.delete_plan(plan.id)
    ctx.planning.delete_objective(o.id)
    ctx.planning.delete_plan(plan.id)
    assert ctx.planning.active_plan() is None


def test_no_automatic_duplication(ctx, plan):
    ctx.planning.finalize_plan(ctx.planning.create_objective(plan.id, "A", weight=100).plan_id)
    assert ctx.planning.active_plan() is None and len(ctx.planning.list_plans()) == 1


# ------------------------------------------------------- modo flexível
def test_flexible_mode_allows_new_objectives_with_pending(ctx, plan):
    ctx.planning.create_objective(plan.id, "A", weight=10)
    ctx.planning.create_objective(plan.id, "B", weight=10)
    assert ctx.planning.can_create_objective(plan.id) == (True, "")
    with pytest.raises(BusinessRuleError):
        ctx.planning.create_objective(plan.id, "obr", weight=10, mandatory=True)    # só no modo obrigatório


def test_flexible_pending_objectives_keep_hurting_evaluation(ctx, plan):
    ctx.planning.create_objective(plan.id, "A", weight=100, deadline=date(2026, 12, 8))
    assert ctx.planning.stats(plan.id).completion_percent == 0.0


# ------------------------------------------------------ modo obrigatório
def test_mandatory_blocks_creation_of_new_objectives(ctx, mplan):
    ctx.planning.create_objective(mplan.id, "Banco de dados", weight=40, deadline=date(2026, 12, 17), mandatory=True)
    ok, why = ctx.planning.can_create_objective(mplan.id)
    assert not ok and "Banco de dados" in why
    with pytest.raises(MandatoryObjectiveActiveError):
        ctx.planning.create_objective(mplan.id, "Outro", weight=10)


def test_two_mandatory_objectives_forbidden(ctx, mplan):
    ctx.planning.create_objective(mplan.id, "M1", weight=40, mandatory=True)
    with pytest.raises(MandatoryObjectiveActiveError):
        ctx.planning.create_objective(mplan.id, "M2", weight=10, mandatory=True)


def test_mandatory_does_not_block_existing_objectives(ctx, mplan):
    a = ctx.planning.create_objective(mplan.id, "Antigo A", weight=20)
    b = ctx.planning.create_objective(mplan.id, "Antigo B", weight=20)
    m = ctx.planning.create_objective(mplan.id, "Obrigatório", weight=60, mandatory=True)
    # objetivos existentes continuam acessíveis, editáveis e concluíveis
    assert ctx.planning.get_objective(a.id).title == "Antigo A"
    assert ctx.planning.update_objective(b.id, "B editado", "", 20).title == "B editado"
    assert ctx.planning.complete_objective(a.id).completed
    assert ctx.planning.complete_objective(b.id).completed
    assert not ctx.planning.get_objective(m.id).completed
    assert len(ctx.planning.objectives(mplan.id)) == 3


def test_mandatory_completion_releases_creation(ctx, mplan):
    m = ctx.planning.create_objective(mplan.id, "Obr", weight=50, mandatory=True)
    ctx.planning.complete_objective(m.id)
    assert ctx.planning.can_create_objective(mplan.id) == (True, "")
    ctx.planning.create_objective(mplan.id, "Livre", weight=20)
    ctx.planning.create_objective(mplan.id, "Novo obrigatório", weight=30, mandatory=True)   # um por vez


def test_mandatory_expiry_without_completion_does_not_block_forever(ctx, mplan, clock):
    m = ctx.planning.create_objective(mplan.id, "Obr", weight=50, deadline=date(2026, 12, 9), mandatory=True)
    clock.set(datetime(2026, 12, 10, 9, 0))
    # ao vencer: encerrado como pendente (prejudica a avaliação) e libera a criação
    ctx.planning.create_objective(mplan.id, "Depois", weight=10)
    obj = ctx.planning.get_objective(m.id)
    assert obj.closed_at is not None and not obj.completed
    assert ctx.planning.mandatory_blocker(mplan.id) is None
    assert ctx.planning.stats(mplan.id).not_done == 1


def test_mandatory_without_deadline_uses_plan_end(ctx, mplan):
    m = ctx.planning.create_objective(mplan.id, "Obr", weight=50, mandatory=True)
    assert m.deadline == END


def test_pending_objectives_listing(ctx, plan):
    ctx.planning.create_objective(plan.id, "A", weight=10)
    assert [o.title for o, _ in ctx.planning.pending_objectives()] == ["A"]
