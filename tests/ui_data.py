"""Conjunto de dados realista APENAS para testes e capturas de tela (nunca incluído no programa)."""
from __future__ import annotations

from datetime import date, datetime

from app.application.study_service import StudyForm


def _study(ctx, clock, minutes, title, cat, **kw):
    ctx.study.start()
    clock.advance(minutes=minutes)
    ctx.study.stop()
    ctx.study.save(StudyForm(title, cat, **kw))


def populate(ctx, clock) -> None:
    cats = {c.name: c.id for c in ctx.study.list_categories()}
    clock.set(datetime(2026, 11, 2, 8, 0))
    ctx.goals.create_recurring([0, 1, 2, 3, 4], 120)
    ctx.goals.create_recurring([5, 6], 240)
    ctx.goals.create_monthly(2026, 11, 30 * 60)
    proj = ctx.projects.create_project("Organizador de Estudos", "App desktop em Python", date(2026, 11, 2),
                                       date(2027, 1, 31))
    ctx.projects.update_project(proj.id, proj.name, proj.description, proj.start_date, proj.due_date,
                                __import__("app.domain.models", fromlist=["ProjectStatus"]).ProjectStatus.EM_ANDAMENTO)
    f_db = ctx.projects.create_folder(proj.id, "Banco de dados")
    f_ui = ctx.projects.create_folder(proj.id, "Interface")
    f_ui2 = ctx.projects.create_folder(proj.id, "Telas", f_ui.id)
    r1 = ctx.projects.create_requirement(proj.id, "Modelar tabelas", "ER completo", f_db.id, date(2026, 12, 20))
    ctx.projects.create_requirement(proj.id, "Migrações", "", f_db.id, date(2026, 12, 18))
    r3 = ctx.projects.create_requirement(proj.id, "Tela de dashboard", "", f_ui2.id)
    ctx.projects.create_requirement(proj.id, "Testes automatizados", "", None, date(2026, 12, 16))
    ctx.projects.complete_requirement(r1.id)
    ctx.projects.add_comment(r3.id, "Usar gráficos próprios")
    p2 = ctx.projects.create_project("Site pessoal", "", date(2026, 11, 10))
    plan = ctx.planning.create_plan("Novembro — base", "Fundamentos", date(2026, 11, 2), date(2026, 11, 29))
    ctx.planning.create_objective(plan.id, "Estudar SQL", "", 40, date(2026, 11, 15))
    ctx.planning.create_objective(plan.id, "Concluir módulo de Python", "", 40, date(2026, 11, 22))
    ctx.planning.create_objective(plan.id, "Ler capítulo de arquitetura", "", 20, date(2026, 11, 29))
    course = ctx.academic.create_course("Engenharia de Software", "Universidade Exemplo", "Bacharelado", "2026")
    teacher = ctx.academic.create_teacher("Prof. Marina Alves", "marina@exemplo.edu")
    d1 = ctx.academic.create_discipline("Banco de Dados", course.id, "SQL e modelagem", 60, teacher.id,
                                        [(1, "19:00", "21:00", "Sala 3"), (3, "19:00", "21:00", "Sala 3")])
    d2 = ctx.academic.create_discipline("Algoritmos", course.id, "", 80, None)
    per = ctx.academic.create_period("1º Bimestre", __import__("app.domain.models", fromlist=["PeriodKind"]).PeriodKind.BIMESTRE)
    ctx.academic.create_grade(8.5, d1.id, per.id, date(2026, 11, 20), "Prova 1")
    ctx.academic.create_grade(6, d2.id, per.id, date(2026, 11, 25), "")
    amounts = [150, 90, 130, 0, 125, 300, 260, 100, 0, 135, 125, 60, 140, 250, 270]
    day = 0
    cur = date(2026, 11, 2)
    while cur <= date(2026, 11, 30):
        clock.set(datetime(cur.year, cur.month, cur.day, 9, 0))
        mins = amounts[day % len(amounts)]
        if cur.day == 9:
            ctx.planning.complete_objective(ctx.planning.objectives(plan.id)[0].id)
        if mins:
            _study(ctx, clock, mins, ["Python avançado", "Modelagem de dados", "Leitura técnica"][day % 3],
                   cats["Programação"] if day % 2 == 0 else cats["Leitura"],
                   project_id=proj.id if day % 2 == 0 else None, discipline_id=d1.id if day % 3 == 1 else None,
                   description="Sessão de estudo", content="Tópicos do dia")
        day += 1
        cur = date.fromordinal(cur.toordinal() + 1)
    clock.set(datetime(2026, 12, 1, 8, 0))
    ctx.planning.expire_overdue()
    try:
        ctx.planning.finalize_plan(plan.id)
    except Exception:       # pesos/estado: seguem os testes abaixo, não é essencial aqui
        pass
    ctx.goals.create_monthly(2026, 12, 40 * 60)
    plan2 = ctx.planning.create_plan("Dezembro — projeto", "Foco no app", date(2026, 12, 1), date(2026, 12, 27))
    ctx.planning.create_objective(plan2.id, "Finalizar interface", "", 50, date(2026, 12, 12))
    ctx.planning.create_objective(plan2.id, "Escrever testes", "", 30, date(2026, 12, 20))
    ctx.planning.create_objective(plan2.id, "Documentar", "", 20, date(2026, 12, 26))
    for d in range(1, 15):
        clock.set(datetime(2026, 12, d, 9, 0))
        mins = amounts[(day + d) % len(amounts)]
        if mins:
            _study(ctx, clock, mins, "Desenvolvimento do app", cats["Programação"], project_id=proj.id)
    clock.set(datetime(2026, 12, 15, 10, 0))
    ctx.startup()
