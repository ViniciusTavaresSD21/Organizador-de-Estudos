from datetime import date

import pytest

from app.application import academic_service
from app.domain.errors import NotFoundError, ValidationError
from app.domain.models import PeriodKind


def test_courses_crud(ctx):
    c = ctx.academic.create_course("Eng. de Software", "UFX", "bacharelado", "2026/1")
    assert (c.institution, c.period) == ("UFX", "2026/1")
    c = ctx.academic.update_course(c.id, "ES", "UFY", "", "2026/2")
    assert c.name == "ES" and c.institution == "UFY"
    ctx.academic.delete_course(c.id)
    with pytest.raises(NotFoundError):
        ctx.academic.get_course(c.id)
    with pytest.raises(ValidationError):
        ctx.academic.create_course(" ")


def test_teachers_and_disciplines_with_schedules(ctx):
    c = ctx.academic.create_course("Curso")
    t = ctx.academic.create_teacher("Maria", "m@x.com")
    with pytest.raises(ValidationError):
        ctx.academic.create_teacher("maria")
    d = ctx.academic.create_discipline("Cálculo I", c.id, "limites", 60, t.id,
                                       schedules=[(0, "08:00", "10:00", "B12"), (2, "08:00", "10:00", "")])
    assert d.teacher_name == "Maria" and d.course_name == "Curso" and d.workload_hours == 60
    sched = ctx.academic.schedules(d.id)
    assert [(s.weekday, s.start_time, s.room) for s in sched] == [(0, "08:00", "B12"), (2, "08:00", "")]
    d = ctx.academic.update_discipline(d.id, "Cálculo II", c.id, "", 80, None, schedules=[(4, "14:00", "16:00", "")])
    assert d.teacher_id is None and len(ctx.academic.schedules(d.id)) == 1
    with pytest.raises(ValidationError):
        ctx.academic.create_discipline("X", schedules=[(0, "10:00", "09:00", "")])
    with pytest.raises(ValidationError):
        ctx.academic.create_discipline("X", schedules=[(9, "08:00", "09:00", "")])
    with pytest.raises(ValidationError):
        ctx.academic.create_discipline("X", schedules=[(0, "8h", "9h", "")])
    with pytest.raises(ValidationError):
        ctx.academic.create_discipline("X", workload_hours=-1)


def test_periods_of_every_kind_and_custom(ctx):
    for kind in PeriodKind:
        ctx.academic.create_period(f"P {kind.value}", kind)
    assert len(ctx.academic.list_periods()) == len(PeriodKind)
    with pytest.raises(ValidationError):
        ctx.academic.create_period("p bimestre")


def test_variable_number_of_grades_no_weights_no_average(ctx):
    c = ctx.academic.create_course("C")
    d = ctx.academic.create_discipline("Mat", c.id)
    p = ctx.academic.create_period("1º Bimestre", PeriodKind.BIMESTRE)
    for v in (3.5, 10, 7, 0, 8.25, 6):
        ctx.academic.create_grade(v, d.id, p.id, date(2026, 5, 1), "obs")
    grades = ctx.academic.list_grades(discipline_id=d.id)
    assert len(grades) == 6 and grades[0].course_id == c.id and grades[0].period_name == "1º Bimestre"
    # nada de pesos/médias/situação no modelo nem na tabela
    cols = {r["name"] for r in ctx.db.query_all("PRAGMA table_info(grades)")}
    assert not ({"weight", "peso", "average", "media", "status", "approved"} & cols)
    for name in dir(ctx.academic):
        assert not any(w in name.lower() for w in ("average", "media", "approv", "aprov", "fail", "reprov"))


def test_grade_validation_and_edit_delete(ctx):
    d = ctx.academic.create_discipline("Mat")
    with pytest.raises(ValidationError):
        ctx.academic.create_grade("abc", d.id)
    with pytest.raises(ValidationError):
        ctx.academic.create_grade(-1, d.id)
    with pytest.raises(ValidationError):
        ctx.academic.create_grade(5, 999)
    g = ctx.academic.create_grade(5, d.id)
    g = ctx.academic.update_grade(g.id, 6.5, d.id, None, date(2026, 1, 2), "ok")
    assert g.value == 6.5 and g.notes == "ok"
    ctx.academic.delete_grade(g.id)
    assert ctx.academic.list_grades() == []


def test_low_grades_do_not_trigger_alerts_or_notifications(ctx, clock):
    d = ctx.academic.create_discipline("Mat")
    ctx.academic.create_grade(0, d.id)
    assert ctx.notifications.check() == []
    assert ctx.dashboard.load().messages == [] or all("nota" not in m.text.lower() for m in ctx.dashboard.load().messages)


def test_delete_discipline_and_course_cascade_rules(ctx, study):
    c = ctx.academic.create_course("C")
    d = ctx.academic.create_discipline("D", c.id)
    ctx.academic.create_grade(7, d.id)
    e = study(30, discipline_id=d.id)
    ctx.academic.delete_course(c.id)                                # disciplina permanece, sem curso
    assert ctx.academic.get_discipline(d.id).course_id is None
    ctx.academic.delete_discipline(d.id)
    assert ctx.academic.list_grades() == []                         # notas da disciplina saem
    assert ctx.study.get_entry(e.id).discipline_id is None         # estudo permanece
