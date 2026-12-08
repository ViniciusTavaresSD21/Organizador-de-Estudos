"""Montagem do conteúdo dos relatórios (independente do formato de saída)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from ..domain import evaluation as ev
from ..domain import planning as plan_rules
from ..domain.clock import Clock
from ..domain.dates import (MONTHS_PT, WEEKDAYS_PT, date_range, fmt_date, fmt_datetime, fmt_hm, fmt_percent,
                            month_bounds)
from ..domain.errors import NotFoundError, ValidationError
from ..domain.models import DayGoalStatus
from ..domain.goals import daily_status
from ..persistence.academic_repo import AcademicRepository
from ..persistence.plan_repo import PlanRepository
from ..persistence.project_repo import ProjectRepository
from ..persistence.study_repo import StudyRepository
from .evaluation_service import EvaluationService
from .goal_service import GoalService
from .project_service import ProjectService

REPORT_KINDS = [
    ("mensal", "Relatório mensal"), ("estudos", "Estudos"), ("categorias", "Categorias"),
    ("projetos", "Projetos"), ("objetivos", "Objetivos"), ("cursos", "Cursos"),
    ("disciplinas", "Disciplinas"), ("notas", "Notas"),
]


@dataclass
class Table:
    heading: str
    columns: list
    rows: list
    note: str = ""


@dataclass
class ChartSpec:
    title: str
    labels: list
    values: list
    unit: str = ""
    kind: str = "bar"


@dataclass
class Report:
    title: str
    subtitle: str
    generated_at: str
    summary: list = field(default_factory=list)        # [(rótulo, valor)]
    tables: list = field(default_factory=list)
    charts: list = field(default_factory=list)

    @property
    def slug(self) -> str:
        import re
        base = re.sub(r"[^A-Za-z0-9]+", "_", self.title.lower().encode("ascii", "ignore").decode()).strip("_")
        return base or "relatorio"


class ReportService:
    def __init__(self, study: StudyRepository, goals: GoalService, plans: PlanRepository, projects: ProjectRepository,
                 project_service: ProjectService, academic: AcademicRepository, evaluation: EvaluationService,
                 clock: Clock):
        self.study, self.goals, self.plans, self.projects = study, goals, plans, projects
        self.project_service, self.academic, self.evaluation, self.clock = project_service, academic, evaluation, clock

    def _new(self, title: str, subtitle: str = "") -> Report:
        return Report(title, subtitle, fmt_datetime(self.clock.now()))

    # --------------------------------------------------------------------- mensal
    def monthly(self, year: int, month: int) -> Report:
        first, last = month_bounds(year, month)
        today = self.clock.today()
        closed = self.evaluation.get_closed(year, month)
        rep = self._new(f"Relatório mensal — {MONTHS_PT[month - 1]}/{year}",
                        "Avaliação encerrada (imutável)" if closed else "Prévia — o mês ainda não foi encerrado")
        studied = self.study.total_seconds(first, last)
        records = self.goals.day_records(first, last)
        with_goal = [r for r in records if r.has_target and (r.date < today or r.met)]
        met = [r for r in with_goal if r.met]
        mg = self.goals.repo.get_monthly_for(year, month)
        if closed:
            score_txt = f"{closed.score:.1f}/100"
            cls = closed.classification + (" · Meta concluída" if closed.monthly_goal_completed else "")
            criteria = closed.criteria
        else:
            res = self.evaluation.preview(year, month)
            score_txt = "—" if res.score is None else f"{res.score:.1f}/100"
            cls = res.display_label
            criteria = [c.to_dict() for c in res.criteria]
        rep.summary = [
            ("Tempo estudado no mês", fmt_hm(studied)),
            ("Meta mensal", fmt_hm(mg.target_minutes * 60) if mg else "Sem meta"),
            ("Percentual da meta mensal", fmt_percent(studied / (mg.target_minutes * 60) * 100) if mg else "—"),
            ("Metas diárias cumpridas", f"{len(met)} de {len(with_goal)}"),
            ("Nota da avaliação", score_txt),
            ("Classificação", cls),
        ]
        rep.tables.append(Table("Critérios da avaliação", ["Critério", "Peso", "Resultado", "Resumo"],
            [[c["label"], f"{c['weight']:.0f}" if c["applicable"] else "—",
              fmt_percent(c["score"] * 100) if c["score"] is not None else "n/a", c["summary"]] for c in criteria]))
        objs = self.plans.objectives_due_between(first, last)
        stats = plan_rules.plan_stats([o for o, _ in objs], today)
        rep.summary += [("Objetivos concluídos", f"{stats.completed} de {stats.total}"),
                        ("Pontualidade", fmt_percent(stats.punctuality_percent))]
        rep.tables.append(Table("Objetivos com prazo no mês",
            ["Objetivo", "Planejamento", "Peso", "Prazo", "Situação"],
            [[o.title, theme, f"{o.weight:.1f}%", fmt_date(o.deadline), plan_rules.outcome(o, today).label]
             for o, theme in objs]))
        studied_by_day = self.study.seconds_by_day(first, last)
        rep.tables.append(Table("Metas diárias",
            ["Data", "Dia", "Meta", "Estudado", "Situação"],
            [[fmt_date(r.date), WEEKDAYS_PT[r.date.weekday()], fmt_hm(r.target_seconds), fmt_hm(r.studied_seconds),
              daily_status(r.date, today, r.target_seconds, r.studied_seconds).label]
             for r in records if r.has_target]))
        rep.charts.append(ChartSpec("Horas estudadas por dia", [str(r.date.day) for r in records],
                                    [round(studied_by_day.get(r.date, 0) / 3600, 2) for r in records], "h"))
        rep.charts.append(ChartSpec("Critérios (resultado %)", [c["label"] for c in criteria if c["applicable"]],
                                    [round(c["score"] * 100, 1) for c in criteria if c["applicable"]], "%"))
        return rep

    # --------------------------------------------------------------------- estudos
    def studies(self, start: date, end: date) -> Report:
        if end < start:
            raise ValidationError("A data final não pode ser anterior à inicial.")
        entries = self.study.search(start, end)
        rep = self._new("Relatório de estudos", f"{fmt_date(start)} a {fmt_date(end)}")
        total = sum(e.duration_seconds for e in entries)
        days = {e.study_date for e in entries}
        rep.summary = [("Registros", str(len(entries))), ("Tempo total", fmt_hm(total)),
                       ("Dias com estudo", str(len(days))),
                       ("Média por dia com estudo", fmt_hm(total / len(days)) if days else "—")]
        rep.tables.append(Table("Registros", ["Data", "Início", "Título", "Categoria", "Projeto", "Disciplina", "Duração"],
            [[fmt_date(e.study_date), e.started_at.strftime("%H:%M"), e.title, e.category_name,
              e.project_name or "—", e.discipline_name or "—", fmt_hm(e.duration_seconds)] for e in entries]))
        by_day = self.study.seconds_by_day(start, end)
        if (end - start).days <= 62:
            ds = list(date_range(start, end))
            rep.charts.append(ChartSpec("Horas por dia", [d.strftime("%d/%m") for d in ds],
                                        [round(by_day.get(d, 0) / 3600, 2) for d in ds], "h"))
        return rep

    def categories(self, start: date, end: date) -> Report:
        rows = self.study.seconds_grouped("category", start, end)
        total = sum(r[2] for r in rows)
        rep = self._new("Relatório por categoria", f"{fmt_date(start)} a {fmt_date(end)}")
        rep.summary = [("Tempo total", fmt_hm(total)), ("Categorias com estudo", str(len(rows)))]
        rep.tables.append(Table("Tempo por categoria", ["Categoria", "Registros", "Tempo", "% do total"],
            [[r[1], str(r[3]), fmt_hm(r[2]), fmt_percent(r[2] / total * 100 if total else 0)] for r in rows]))
        rep.charts.append(ChartSpec("Horas por categoria", [r[1] for r in rows], [round(r[2] / 3600, 2) for r in rows], "h"))
        return rep

    # -------------------------------------------------------------------- projetos
    def projects_report(self, project_id: Optional[int] = None) -> Report:
        projs = [self.project_service.get_project(project_id)] if project_id else self.projects.list_projects()
        rep = self._new("Relatório de projetos", projs[0].name if project_id and projs else "Todos os projetos")
        overview = [(p, self.project_service.project_progress(p.id)) for p in projs]
        rep.summary = [("Projetos", str(len(projs))),
                       ("Em andamento", str(sum(1 for p, _ in overview if p.status.value == "em_andamento"))),
                       ("Concluídos", str(sum(1 for p, _ in overview if p.status.value == "concluido")))]
        studied = {r[0]: r[2] for r in self.study.seconds_grouped("project")}
        rep.tables.append(Table("Projetos", ["Projeto", "Status", "Início", "Prazo", "Requisitos", "Progresso", "Tempo estudado"],
            [[p.name, p.status.label, fmt_date(p.start_date), fmt_date(p.due_date),
              f"{pr.done}/{pr.total}", "Sem progresso definido" if pr.percent is None else fmt_percent(pr.percent),
              fmt_hm(studied.get(p.id, 0))] for p, pr in overview]))
        for p, _ in overview[:50]:
            reqs = self.projects.list_requirements(p.id)
            if project_id or reqs:
                rep.tables.append(Table(f"Requisitos — {p.name}", ["Título", "Status", "Categoria", "Prazo", "Conclusão"],
                    [[r.title, r.status.label, r.category_name or "—", fmt_date(r.due_date),
                      fmt_datetime(r.completed_at)] for r in reqs]))
        pct = [(p.name, pr.percent) for p, pr in overview if pr.percent is not None]
        if pct:
            rep.charts.append(ChartSpec("Progresso dos projetos", [n for n, _ in pct], [round(v, 1) for _, v in pct], "%"))
        return rep

    # -------------------------------------------------------------------- objetivos
    def objectives(self, plan_id: Optional[int] = None) -> Report:
        today = self.clock.today()
        if plan_id:
            plan = self.plans.get_plan(plan_id)
            if plan is None:
                raise NotFoundError("Planejamento não encontrado.")
            objs = [(o, plan.theme) for o in self.plans.list_objectives(plan_id)]
            subtitle = f"{plan.theme} ({fmt_date(plan.start_date)} a {fmt_date(plan.end_date)})"
        else:
            objs = [(o, next((p.theme for p in self.plans.list_plans() if p.id == o.plan_id), "")) for o in self.plans.all_objectives()]
            subtitle = "Todos os planejamentos"
        stats = plan_rules.plan_stats([o for o, _ in objs], today)
        rep = self._new("Relatório de objetivos", subtitle)
        rep.summary = [("Objetivos", str(stats.total)), ("Concluídos", str(stats.completed)),
                       ("Concluídos no prazo", str(stats.on_time)), ("Concluídos com atraso", str(stats.late)),
                       ("Não realizados", str(stats.not_done)), ("Pendentes", str(stats.pending)),
                       ("Cumprimento (ponderado)", fmt_percent(stats.completion_percent)),
                       ("Pontualidade", fmt_percent(stats.punctuality_percent))]
        rep.tables.append(Table("Objetivos", ["Objetivo", "Planejamento", "Peso", "Prazo", "Obrigatório", "Situação"],
            [[o.title, theme, f"{o.weight:.1f}%", fmt_date(o.deadline), "Sim" if o.is_mandatory else "Não",
              plan_rules.outcome(o, today).label] for o, theme in objs]))
        rep.charts.append(ChartSpec("Objetivos por situação", ["No prazo", "Atrasados", "Não realizados", "Pendentes"],
                                    [stats.on_time, stats.late, stats.not_done, stats.pending], ""))
        return rep

    # ---------------------------------------------------------------- acadêmicos
    def courses(self) -> Report:
        rep = self._new("Relatório de cursos")
        cs = self.academic.list_courses()
        rep.summary = [("Cursos", str(len(cs)))]
        rep.tables.append(Table("Cursos", ["Curso", "Instituição", "Ano/Período", "Disciplinas", "Descrição"],
            [[c.name, c.institution or "—", c.period or "—", str(self.academic.count_disciplines_of_course(c.id)),
              c.description or "—"] for c in cs]))
        return rep

    def disciplines(self, course_id: Optional[int] = None) -> Report:
        rep = self._new("Relatório de disciplinas")
        ds = self.academic.list_disciplines(course_id)
        scheds: dict[int, list] = {}
        for s in self.academic.list_schedules():
            scheds.setdefault(s.discipline_id, []).append(
                f"{WEEKDAYS_PT[s.weekday][:3]} {s.start_time}-{s.end_time}" + (f" ({s.room})" if s.room else ""))
        studied = {r[0]: r[2] for r in self.study.seconds_grouped("discipline")}
        rep.summary = [("Disciplinas", str(len(ds)))]
        rep.tables.append(Table("Disciplinas", ["Disciplina", "Curso", "Professor", "Carga horária", "Horários", "Tempo estudado"],
            [[d.name, d.course_name or "—", d.teacher_name or "—",
              "—" if d.workload_hours is None else f"{d.workload_hours:g} h", "; ".join(scheds.get(d.id, [])) or "—",
              fmt_hm(studied.get(d.id, 0))] for d in ds]))
        return rep

    def grades(self, course_id=None, discipline_id=None, period_id=None) -> Report:
        rep = self._new("Relatório de notas", "Registro de notas — sem médias nem situação")
        gs = self.academic.list_grades(course_id, discipline_id, period_id)
        rep.summary = [("Notas registradas", str(len(gs)))]
        rep.tables.append(Table("Notas", ["Data", "Curso", "Disciplina", "Período", "Nota", "Observações"],
            [[fmt_date(g.grade_date), g.course_name or "—", g.discipline_name, g.period_name or "—",
              f"{g.value:g}", g.notes or "—"] for g in gs]))
        return rep

    # -------------------------------------------------------------------- despacho
    def build(self, kind: str, **params) -> Report:
        today = self.clock.today()
        first, last = month_bounds(today.year, today.month)
        if kind == "mensal":
            return self.monthly(params.get("year", today.year), params.get("month", today.month))
        if kind == "estudos":
            return self.studies(params.get("start", first), params.get("end", last))
        if kind == "categorias":
            return self.categories(params.get("start", first), params.get("end", last))
        if kind == "projetos":
            return self.projects_report(params.get("project_id"))
        if kind == "objetivos":
            return self.objectives(params.get("plan_id"))
        if kind == "cursos":
            return self.courses()
        if kind == "disciplinas":
            return self.disciplines(params.get("course_id"))
        if kind == "notas":
            return self.grades(params.get("course_id"), params.get("discipline_id"), params.get("period_id"))
        raise ValidationError(f"Tipo de relatório desconhecido: {kind}")
