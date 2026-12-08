from datetime import date, datetime

import pytest

from app.application.project_service import DELETE_ALL, MOVE_TO_PARENT
from app.domain.errors import (BusinessRuleError, FolderNotEmptyError, NotFoundError, ValidationError)
from app.domain.models import ProjectStatus, RequirementStatus

D = date(2026, 12, 7)


@pytest.fixture
def proj(ctx):
    return ctx.projects.create_project("App", "desc", D)


def test_create_edit_delete_project(ctx):
    p = ctx.projects.create_project("  Meu projeto ", "d", D, date(2026, 12, 31), ProjectStatus.EM_ANDAMENTO)
    assert p.name == "Meu projeto" and p.status == ProjectStatus.EM_ANDAMENTO
    p2 = ctx.projects.update_project(p.id, "Novo", "x", D, None, ProjectStatus.PAUSADO)   # sem prazo
    assert p2.due_date is None and p2.status == ProjectStatus.PAUSADO
    ctx.projects.delete_project(p.id)
    with pytest.raises(NotFoundError):
        ctx.projects.get_project(p.id)


def test_project_without_deadline_and_all_statuses(ctx):
    for st in ProjectStatus:
        assert ctx.projects.create_project(f"P-{st.value}", "", D, None, st).status == st


def test_project_validation(ctx):
    with pytest.raises(ValidationError):
        ctx.projects.create_project("", "", D)
    with pytest.raises(ValidationError):
        ctx.projects.create_project("x", "", D, date(2026, 1, 1))     # prazo antes do início


def test_progress_formula_and_undefined(ctx, proj):
    assert ctx.projects.project_progress(proj.id).percent is None     # sem requisitos
    r1 = ctx.projects.create_requirement(proj.id, "a")
    ctx.projects.create_requirement(proj.id, "b")
    ctx.projects.create_requirement(proj.id, "c")
    ctx.projects.create_requirement(proj.id, "d")
    ctx.projects.complete_requirement(r1.id)
    pr = ctx.projects.project_progress(proj.id)
    assert (pr.done, pr.total, pr.percent) == (1, 4, 25.0)


def test_requirement_lifecycle(ctx, proj, clock):
    cat = ctx.projects.list_requirement_categories()[0]
    r = ctx.projects.create_requirement(proj.id, "Login", "tela", None, date(2026, 12, 20), cat.id)
    assert r.status == RequirementStatus.PENDENTE and r.completed_at is None and r.category_name == cat.name
    r = ctx.projects.update_requirement(r.id, "Login v2", "x", None, None)
    assert r.title == "Login v2" and r.due_date is None
    r = ctx.projects.set_requirement_status(r.id, RequirementStatus.EM_ANDAMENTO)
    assert r.status == RequirementStatus.EM_ANDAMENTO
    r = ctx.projects.complete_requirement(r.id)
    assert r.completed_at == clock.now()
    r = ctx.projects.set_requirement_status(r.id, RequirementStatus.PENDENTE)   # reabrir limpa a data
    assert r.completed_at is None
    ctx.projects.delete_requirement(r.id)
    with pytest.raises(NotFoundError):
        ctx.projects.get_requirement(r.id)


def test_comments(ctx, proj, clock):
    r = ctx.projects.create_requirement(proj.id, "x")
    c = ctx.projects.add_comment(r.id, " olá ")
    clock.advance(minutes=1)
    ctx.projects.add_comment(r.id, "segundo")
    assert [x.body for x in ctx.projects.comments(r.id)] == ["olá", "segundo"]
    with pytest.raises(ValidationError):
        ctx.projects.add_comment(r.id, "  ")


def test_requirement_categories(ctx):
    c = ctx.projects.create_requirement_category("Segurança")
    with pytest.raises(ValidationError):
        ctx.projects.create_requirement_category("segurança")
    ctx.projects.delete_requirement_category(c.id)
    with pytest.raises(BusinessRuleError):
        ctx.projects.delete_requirement_category(ctx.projects.list_requirement_categories()[0].id)


def test_folders_and_subfolders_tree_with_progress(ctx, proj):
    src = ctx.projects.create_folder(proj.id, "src")
    ui = ctx.projects.create_folder(proj.id, "ui", src.id)
    deep = ctx.projects.create_folder(proj.id, "widgets", ui.id)
    r1 = ctx.projects.create_requirement(proj.id, "r1", folder_id=ui.id)
    r2 = ctx.projects.create_requirement(proj.id, "r2", folder_id=deep.id)
    ctx.projects.create_requirement(proj.id, "solta")
    ctx.projects.complete_requirement(r2.id)
    tree = ctx.projects.tree(proj.id)
    assert len(tree.root_requirements) == 1
    n_src = tree.folders[0]
    assert n_src.folder.name == "src" and n_src.children[0].folder.name == "ui"
    assert (n_src.progress.done, n_src.progress.total) == (1, 2)           # inclui subpastas
    assert (n_src.children[0].children[0].progress.percent) == 100.0
    assert (tree.progress.done, tree.progress.total) == (1, 3)


def test_folder_validation(ctx, proj):
    ctx.projects.create_folder(proj.id, "a")
    with pytest.raises(ValidationError):
        ctx.projects.create_folder(proj.id, "A")                           # duplicada no mesmo nível
    with pytest.raises(ValidationError):
        ctx.projects.create_folder(proj.id, "")
    other = ctx.projects.create_project("Outro", "", D)
    f_other = ctx.projects.create_folder(other.id, "x")
    with pytest.raises(ValidationError):
        ctx.projects.create_folder(proj.id, "y", f_other.id)               # pai de outro projeto
    f = ctx.projects.create_folder(proj.id, "b")
    assert ctx.projects.rename_folder(f.id, "c").name == "c"


def test_move_requirement_between_folders(ctx, proj):
    a = ctx.projects.create_folder(proj.id, "a")
    b = ctx.projects.create_folder(proj.id, "b")
    r = ctx.projects.create_requirement(proj.id, "r", folder_id=a.id)
    assert ctx.projects.move_requirement(r.id, b.id).folder_id == b.id
    assert ctx.projects.move_requirement(r.id, None).folder_id is None
    other = ctx.projects.create_project("O", "", D)
    fo = ctx.projects.create_folder(other.id, "z")
    with pytest.raises(ValidationError):
        ctx.projects.move_requirement(r.id, fo.id)


def test_delete_non_empty_folder_requires_choice(ctx, proj):
    f = ctx.projects.create_folder(proj.id, "f")
    ctx.projects.create_requirement(proj.id, "r", folder_id=f.id)
    with pytest.raises(FolderNotEmptyError):
        ctx.projects.delete_folder(f.id)
    assert ctx.projects.get_project(proj.id)                                # nada foi perdido
    assert len(ctx.projects.tree(proj.id).folders) == 1


def test_delete_folder_moving_content_to_parent(ctx, proj):
    root = ctx.projects.create_folder(proj.id, "root")
    mid = ctx.projects.create_folder(proj.id, "mid", root.id)
    leaf = ctx.projects.create_folder(proj.id, "leaf", mid.id)
    ctx.projects.create_folder(proj.id, "leaf", root.id)                    # conflito de nome no destino
    r = ctx.projects.create_requirement(proj.id, "r", folder_id=mid.id)
    ctx.projects.delete_folder(mid.id, MOVE_TO_PARENT)
    assert ctx.projects.get_requirement(r.id).folder_id == root.id
    names = sorted(n.folder.name for n in ctx.projects.tree(proj.id).folders[0].children)
    assert names == ["leaf", "leaf (2)"]                                    # renomeado, sem perda


def test_delete_folder_moving_to_project_root(ctx, proj):
    f = ctx.projects.create_folder(proj.id, "f")
    r = ctx.projects.create_requirement(proj.id, "r", folder_id=f.id)
    ctx.projects.delete_folder(f.id, MOVE_TO_PARENT)
    assert ctx.projects.get_requirement(r.id).folder_id is None


def test_delete_folder_with_everything(ctx, proj):
    f = ctx.projects.create_folder(proj.id, "f")
    sub = ctx.projects.create_folder(proj.id, "s", f.id)
    r = ctx.projects.create_requirement(proj.id, "r", folder_id=sub.id)
    ctx.projects.delete_folder(f.id, DELETE_ALL)
    with pytest.raises(NotFoundError):
        ctx.projects.get_requirement(r.id)


def test_delete_empty_folder_needs_no_strategy(ctx, proj):
    f = ctx.projects.create_folder(proj.id, "f")
    ctx.projects.delete_folder(f.id)
    assert ctx.projects.tree(proj.id).folders == []


def test_delete_project_keeps_study_history(ctx, proj, study):
    e = study(30, project_id=proj.id)
    ctx.projects.create_requirement(proj.id, "r")
    ctx.projects.delete_project(proj.id)
    kept = ctx.study.get_entry(e.id)
    assert kept.project_id is None and kept.duration_seconds == 1800


def test_projects_overview_and_deadlines_in_calendar(ctx):
    p = ctx.projects.create_project("P", "", D, date(2026, 12, 10))
    ctx.projects.create_requirement(p.id, "r", due_date=date(2026, 12, 9))
    assert ctx.projects.overview()[0][1].percent == 0.0
    assert len(ctx.calendar.day_detail(date(2026, 12, 10)).projects) == 1
    assert len(ctx.calendar.day_detail(date(2026, 12, 9)).requirements) == 1
