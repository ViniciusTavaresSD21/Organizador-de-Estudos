import json
import os
import shutil
import sqlite3
import stat
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.application.context import AppContext
from app.application.maintenance_service import CONFIRM_WORD
from app.config import Paths
from app.domain.errors import BackupError, BusinessRuleError, ValidationError
from app.infrastructure.backup import BackupManager, check_file_integrity
from app.infrastructure.database import Database, DatabaseCorruptError, DatabaseTooNewError
from app.infrastructure.exporters import export_pdf, export_xlsx
from app.infrastructure.schema import DEFAULT_CATEGORIES, LATEST_VERSION


# ------------------------------------------------------------- banco de dados
def test_database_created_automatically_empty_with_only_essentials(tmp_path):
    db = Database(tmp_path / "a" / "b" / "x.db").open()
    assert db.schema_version() == LATEST_VERSION
    assert db.integrity_check() == (True, "ok")
    names = {r["name"] for r in db.query_all("SELECT name FROM categories")}
    assert names == set(DEFAULT_CATEGORIES)
    for table in ("study_entries", "projects", "requirements", "daily_goals", "monthly_goals", "weekly_plans",
                  "objectives", "monthly_evaluations", "courses", "disciplines", "grades", "active_session",
                  "settings", "notification_log", "teachers", "folders"):
        assert db.scalar(f"SELECT COUNT(*) FROM {table}") == 0, table
    db.close()


def test_foreign_keys_and_constraints_enforced(ctx):
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("INSERT INTO folders (project_id, name) VALUES (999, 'x')")
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("INSERT INTO projects (name, start_date, status) VALUES ('x','2026-01-01','invalido')")
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("INSERT INTO projects (name, start_date, due_date) VALUES ('x','2026-02-01','2026-01-01')")
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("INSERT INTO requirements (project_id, title, status) VALUES (1, 'x', 'concluido')")


def test_indexes_exist(ctx):
    idx = {r["name"] for r in ctx.db.query_all("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"idx_study_date", "idx_requirements_project", "idx_objectives_plan", "uq_single_active_plan"} <= idx


def test_transaction_rollback_and_nested_savepoint(ctx):
    with pytest.raises(RuntimeError):
        with ctx.db.transaction():
            ctx.db.execute("INSERT INTO teachers (name) VALUES ('A')")
            raise RuntimeError("falha")
    assert ctx.db.scalar("SELECT COUNT(*) FROM teachers") == 0
    with ctx.db.transaction():
        ctx.db.execute("INSERT INTO teachers (name) VALUES ('A')")
        with pytest.raises(RuntimeError):
            with ctx.db.transaction():
                ctx.db.execute("INSERT INTO teachers (name) VALUES ('B')")
                raise RuntimeError
    assert [r["name"] for r in ctx.db.query_all("SELECT name FROM teachers")] == ["A"]


def test_atomic_save_of_study(ctx, clock, category, monkeypatch):
    ctx.study.start()
    clock.advance(minutes=5)
    ctx.study.stop()
    from app.application.study_service import StudyForm
    monkeypatch.setattr(ctx.study.repo, "delete_active", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        ctx.study.save(StudyForm("x", category.id))
    assert ctx.study.repo.count_entries() == 0 and ctx.study.current() is not None   # tudo ou nada


def test_migration_runs_pending_and_creates_safety_copy(tmp_path):
    path = tmp_path / "m.db"
    copies = []
    m1 = [(1, lambda c: c.executescript("BEGIN; CREATE TABLE t(a); PRAGMA user_version = 1; COMMIT;"))]
    Database(path, migrations=m1).open().close()

    def m2(c):
        c.executescript("BEGIN; ALTER TABLE t ADD COLUMN b; PRAGMA user_version = 2; COMMIT;")
    db = Database(path, migrations=m1 + [(2, m2)], pre_migrate=lambda p: copies.append(p)).open()
    assert db.schema_version() == 2 and copies == [path]
    assert [r["name"] for r in db.query_all("PRAGMA table_info(t)")] == ["a", "b"]
    db.close()


def test_failed_migration_is_rolled_back(tmp_path):
    path = tmp_path / "m.db"
    m1 = [(1, lambda c: c.executescript("BEGIN; CREATE TABLE t(a); PRAGMA user_version = 1; COMMIT;"))]
    Database(path, migrations=m1).open().close()

    def bad(c):
        c.executescript("BEGIN; ALTER TABLE t ADD COLUMN b; SELECT * FROM inexistente; PRAGMA user_version = 2; COMMIT;")
    with pytest.raises(sqlite3.Error):
        Database(path, migrations=m1 + [(2, bad)]).open()
    chk = Database(path, migrations=m1).open()
    assert chk.schema_version() == 1 and [r["name"] for r in chk.query_all("PRAGMA table_info(t)")] == ["a"]
    chk.close()


def test_newer_database_refused_and_corrupt_detected(tmp_path):
    path = tmp_path / "n.db"
    db = Database(path).open()
    db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(DatabaseTooNewError):
        Database(path).open()
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"isto nao e um banco sqlite" * 100)
    with pytest.raises(DatabaseCorruptError):
        Database(bad).open()


# --------------------------------------------------------------------- backup
def test_backup_created_valid_readonly_with_manifest(ctx, study):
    study(10)
    res = ctx.backup.create_backup()
    assert res.ok
    path = ctx.paths.backup_dir / res.file
    assert path.exists() and check_file_integrity(path) == (True, "ok")
    assert not os.access(path, os.W_OK) or os.geteuid() == 0          # somente leitura (root ignora)
    assert stat.S_IMODE(path.stat().st_mode) & stat.S_IWUSR == 0
    manifest = json.loads(ctx.backup.manifest_path.read_text())
    assert manifest[res.file]["sha256"] and manifest[res.file]["integrity"] == "ok"
    assert ctx.backup.verify(res.file) == (True, "ok")
    assert not list(ctx.paths.backup_dir.glob("*.tmp"))
    # o backup contém os dados
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM study_entries").fetchone()[0] == 1
    conn.close()


def test_backup_is_daily_and_pending_runs_when_app_opens_later(ctx, clock):
    assert ctx.backup.is_due()
    assert ctx.backup.ensure_daily_backup().ok
    assert not ctx.backup.is_due() and ctx.backup.ensure_daily_backup() is None   # 1 por dia
    clock.advance(hours=3)
    assert ctx.backup.ensure_daily_backup() is None
    clock.set(datetime(2026, 12, 8, 0, 5))                                          # dia seguinte
    assert ctx.backup.is_due()
    # PC desligado por 4 dias: ao abrir, faz o backup pendente (um só)
    clock.set(datetime(2026, 12, 12, 8, 0))
    assert ctx.backup.ensure_daily_backup().ok
    assert len(ctx.backup.list_backups()) == 2


def test_retention_keeps_only_last_30_and_removes_oldest(ctx, clock):
    for i in range(35):
        clock.set(datetime(2026, 1, 1, 8, 0) + timedelta(days=i))
        assert ctx.backup.create_backup().ok
    recs = ctx.backup.list_backups()
    assert len(recs) == 30
    names = [r.file for r in recs]
    assert names[0] == "backup_2026-02-04_080000.db"                                # mais recente
    assert names[-1] == "backup_2026-01-06_080000.db"                               # as 5 mais antigas saíram
    manifest = json.loads(ctx.backup.manifest_path.read_text())
    assert len(manifest) == 30


def test_backup_does_not_overwrite_existing_copies(ctx, clock):
    a = ctx.backup.create_backup()
    b = ctx.backup.create_backup()                                                  # mesmo segundo
    assert a.file != b.file and len(ctx.backup.list_backups()) == 2


def test_backup_failure_is_reported_logged_and_preserves_previous(ctx, clock, monkeypatch):
    ok = ctx.backup.create_backup()
    def boom(self, target):
        raise OSError("disco cheio")
    monkeypatch.setattr(BackupManager, "_copy_database", boom)
    res = ctx.backup.create_backup()
    assert not res.ok and "disco cheio" in res.message
    assert [r.file for r in ctx.backup.list_backups()] == [ok.file]                # anterior preservado
    assert not list(ctx.paths.backup_dir.glob("*.tmp"))
    st = ctx.backup.status()
    assert st.last_result == "failed" and st.failures and "disco cheio" in st.failures[0]["message"]
    assert st.last_success_at is not None


def test_failed_backup_does_not_stop_app_use(ctx, clock, monkeypatch, category):
    monkeypatch.setattr(BackupManager, "_copy_database", lambda s, t: (_ for _ in ()).throw(OSError("x")))
    rep = ctx.startup()
    assert rep.backup is not None and not rep.backup.ok and rep.errors == []
    ctx.goals.create_recurring(0, 30)                                               # app continua funcional


def test_failed_backup_retry_is_throttled_then_retried(ctx, clock, monkeypatch):
    monkeypatch.setattr(BackupManager, "_copy_database", lambda s, t: (_ for _ in ()).throw(OSError("x")))
    assert ctx.backup.ensure_daily_backup() is not None
    assert ctx.backup.ensure_daily_backup() is None                                 # não insiste a cada minuto
    clock.advance(minutes=31)
    assert ctx.backup.ensure_daily_backup() is not None                             # tenta de novo depois


def test_corrupted_backup_detected(ctx):
    res = ctx.backup.create_backup()
    path = ctx.paths.backup_dir / res.file
    os.chmod(path, 0o644)
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF
    path.write_bytes(bytes(data))
    ok, msg = ctx.backup.verify(res.file)
    assert not ok and ("SHA-256" in msg or "integridade" in msg)
    assert ctx.backup.verify_all()[res.file][0] is False
    assert ctx.backup.latest_valid_backup() is None


def test_verify_blocks_path_traversal(ctx):
    assert ctx.backup.verify("../../etc/passwd")[0] is False


def test_restore_recovers_data_and_keeps_safety_copy(ctx, clock, study):
    study(10, "antes")
    res = ctx.backup.create_backup()
    study(20, "depois")
    assert ctx.study.repo.count_entries() == 2
    safety = ctx.maintenance.restore_backup(res.file)
    assert ctx.study.repo.count_entries() == 1                                      # voltou ao estado do backup
    assert ctx.study.history("tudo", date.today()).entries[0].title == "antes"
    assert safety is not None and safety.exists()                                   # estado anterior preservado
    assert check_file_integrity(safety)[0]
    assert ctx.db.integrity_check()[0] and ctx.db.is_open
    study(5, "novo")                                                                # app segue utilizável
    assert ctx.study.repo.count_entries() == 2


def test_restore_refuses_invalid_backup_and_keeps_current_data(ctx, study):
    study(10)
    res = ctx.backup.create_backup()
    p = ctx.paths.backup_dir / res.file
    os.chmod(p, 0o644)
    p.write_bytes(b"lixo")
    with pytest.raises(BackupError):
        ctx.maintenance.restore_backup(res.file)
    assert ctx.study.repo.count_entries() == 1 and ctx.db.is_open


def test_restore_into_fresh_install(tmp_path, clock, study, ctx):
    study(15)
    res = ctx.backup.create_backup()
    new_paths = Paths(tmp_path / "novo")
    new_paths.ensure()
    shutil.copy(ctx.paths.backup_dir / res.file, new_paths.backup_dir / res.file)
    shutil.copy(ctx.backup.manifest_path, new_paths.backup_dir / "backups_manifest.json")
    ctx2 = AppContext(new_paths, clock)
    ctx2.maintenance.restore_backup(res.file)
    assert ctx2.study.repo.count_entries() == 1
    ctx2.db.close()


def test_status_reports_everything_settings_screen_needs(ctx):
    ctx.backup.create_backup()
    st = ctx.maintenance.backup_status()
    assert st.count == 1 and st.total_bytes > 0 and st.location == str(ctx.paths.backup_dir)
    assert st.last_result == "ok" and st.last_success_at is not None and not st.due
    info = ctx.maintenance.storage_info()
    assert info.db_bytes > 0 and info.backup_count == 1


def test_no_manual_backup_api_in_services(ctx):
    assert not hasattr(ctx.maintenance, "create_backup") and not hasattr(ctx.maintenance, "manual_backup")


def test_backup_with_open_wal_database_is_consistent(ctx, study):
    study(10)                                          # dados ainda no WAL
    res = ctx.backup.create_backup()
    conn = sqlite3.connect(ctx.paths.backup_dir / res.file)
    assert conn.execute("SELECT COUNT(*) FROM study_entries").fetchone()[0] == 1
    conn.close()


# --------------------------------------------------------- limpeza / configurações
def test_clear_data_requires_confirmation_and_makes_safety_copy(ctx, study):
    study(10)
    ctx.projects.create_project("P", "", date(2026, 12, 1))
    ctx.goals.create_recurring(0, 60)
    plan = ctx.planning.create_plan("T", "", date(2026, 12, 7), date(2026, 12, 13))
    ctx.planning.create_objective(plan.id, "A", weight=100)
    with pytest.raises(BusinessRuleError):
        ctx.maintenance.clear_all_data("")
    with pytest.raises(BusinessRuleError):
        ctx.maintenance.clear_all_data("sim")
    assert ctx.study.repo.count_entries() == 1                                      # nada foi apagado
    safety = ctx.maintenance.clear_all_data(CONFIRM_WORD.lower())
    assert safety.exists()
    for t in ("study_entries", "projects", "daily_goals", "weekly_plans", "objectives"):
        assert ctx.db.scalar(f"SELECT COUNT(*) FROM {t}") == 0
    assert len(ctx.study.list_categories()) == len(DEFAULT_CATEGORIES)
    ctx.study.start()                                                               # segue utilizável
    # e a cópia de segurança contém os dados antigos
    conn = sqlite3.connect(safety)
    assert conn.execute("SELECT COUNT(*) FROM study_entries").fetchone()[0] == 1
    conn.close()


def test_maintenance_flag_is_off_after_clear(ctx, study):
    study(10)
    ctx.maintenance.clear_all_data("LIMPAR")
    assert ctx.db.scalar("SELECT active FROM maintenance_flag") == 0
    ctx.study.start()
    from app.application.study_service import StudyForm


def test_settings_defaults_validation_and_restore(ctx):
    assert ctx.settings.get("font_size") == 10 and ctx.settings.get("ui_scale") == 100
    ctx.settings.set_many({"font_size": 14, "ui_scale": 120, "notify_time_goals": "21:30"})
    assert ctx.settings.get("font_size") == 14
    for key, bad in [("font_size", 3), ("ui_scale", 500), ("notify_time_goals", "25:00"),
                     ("deadline_alert_days", -1), ("inexistente", 1)]:
        with pytest.raises(ValidationError):
            ctx.settings.set(key, bad)
    with pytest.raises(ValidationError):
        ctx.settings.set_many({"font_size": 12, "ui_scale": 5})                      # tudo ou nada
    assert ctx.settings.get("font_size") == 14
    ctx.maintenance.restore_default_settings()
    assert ctx.settings.get("font_size") == 10 and ctx.settings.get("notify_time_goals") == "20:00"


def test_restore_default_settings_keeps_user_data(ctx, study):
    study(10)
    ctx.settings.set("font_size", 16)
    ctx.maintenance.restore_default_settings()
    assert ctx.study.repo.count_entries() == 1


def test_theme_is_not_persisted(ctx):
    assert "theme" not in ctx.settings.all()


def test_events_published_on_changes(ctx):
    topics = []
    ctx.events.subscribe(topics.append)
    ctx.goals.create_recurring(0, 30)
    ctx.projects.create_project("P", "", date(2026, 12, 1))
    ctx.study.start()
    assert {"goals", "projects", "session"} <= set(topics)


def test_event_subscriber_error_does_not_break_operation(ctx):
    ctx.events.subscribe(lambda t: 1 / 0)
    ctx.goals.create_recurring(0, 30)
    assert len(ctx.goals.list_daily()) == 1


# ---------------------------------------------------------------- notificações
def test_notification_daily_goal_after_time_only_once(ctx, clock, study):
    ctx.goals.create_recurring(0, 120)
    clock.set(datetime(2026, 12, 7, 19, 59))
    assert ctx.notifications.check() == []                                          # antes do horário
    clock.set(datetime(2026, 12, 7, 20, 0))
    n = ctx.notifications.check()
    assert len(n) == 1 and n[0].kind == "meta_diaria" and "2h" in n[0].message
    assert ctx.notifications.check() == []                                          # sem repetir
    assert ctx.notifications.unread_count() == 1
    ctx.notifications.mark_all_read()
    assert ctx.notifications.unread_count() == 0
    clock.set(datetime(2026, 12, 14, 20, 0))                                        # próxima segunda: de novo
    assert len(ctx.notifications.check()) == 1


def test_no_notification_when_goal_met_or_no_goal(ctx, clock, study):
    ctx.goals.create_recurring(0, 30)
    study(30)
    clock.set(datetime(2026, 12, 7, 21, 0))
    assert ctx.notifications.check() == []
    clock.set(datetime(2026, 12, 9, 21, 0))                                          # quarta sem meta
    assert ctx.notifications.check() == []


def test_notification_deadlines_projects_requirements_objectives(ctx, clock):
    p = ctx.projects.create_project("Proj", "", date(2026, 12, 1), date(2026, 12, 8))
    ctx.projects.create_requirement(p.id, "Req", due_date=date(2026, 12, 9))
    plan = ctx.planning.create_plan("Sem", "", date(2026, 12, 7), date(2026, 12, 13))
    ctx.planning.create_objective(plan.id, "Obj", weight=100, deadline=date(2026, 12, 8))
    ctx.projects.create_requirement(p.id, "Longe", due_date=date(2026, 12, 30))
    clock.set(datetime(2026, 12, 7, 9, 0))
    kinds = sorted(n.kind.split(":")[0] for n in ctx.notifications.check())
    assert kinds == ["obj_prazo", "proj_prazo", "req_prazo"]
    assert ctx.notifications.check() == []


def test_notification_overdue_objective_once(ctx, clock):
    plan = ctx.planning.create_plan("Sem", "", date(2026, 12, 7), date(2026, 12, 13))
    ctx.planning.create_objective(plan.id, "Obj", weight=100, deadline=date(2026, 12, 8))
    clock.set(datetime(2026, 12, 10, 9, 30))
    ctx.planning.expire_overdue()
    assert [n.kind.split(":")[0] for n in ctx.notifications.check()] == ["obj_vencido"]
    clock.set(datetime(2026, 12, 11, 9, 30))
    assert ctx.notifications.check() == []                                          # não repete todo dia


def test_notification_monthly_goal_at_risk(ctx, clock, study):
    clock.set(datetime(2026, 12, 15, 9, 0))
    ctx.goals.create_monthly(2026, 12, 3000)                                        # 50 h, nada estudado
    clock.set(datetime(2026, 12, 15, 18, 0))
    assert [n.kind for n in ctx.notifications.check()] == ["meta_mensal"]


def test_notifications_can_be_disabled_and_time_configured(ctx, clock):
    ctx.goals.create_recurring(0, 120)
    clock.set(datetime(2026, 12, 7, 20, 30))
    ctx.settings.set("notifications_enabled", False)
    assert ctx.notifications.check() == []
    ctx.settings.set("notifications_enabled", True)
    ctx.settings.set("notify_time_goals", "22:00")
    assert ctx.notifications.check() == []
    ctx.settings.set("notify_time_goals", "20:00")
    assert len(ctx.notifications.check()) == 1


# ------------------------------------------------------------------ mensagens
def test_dashboard_messages_vary_and_avoid_recent_repetition(ctx, clock):
    ctx.goals.create_recurring(list(range(7)), 120)
    seen = []
    for _ in range(8):
        data = ctx.dashboard.load()
        assert data.messages
        seen.append(data.messages[0].key)
    assert len(set(seen)) == 8                                                       # 8 variações, nenhuma repetida
    from app.domain.messages import TEMPLATES
    assert all(len(v) >= 8 for v in TEMPLATES.values())


def test_messages_cover_situations(ctx, clock, study):
    clock.set(datetime(2026, 12, 20, 10, 0))
    ctx.goals.create_monthly(2026, 12, 3000)
    ctx.goals.create_recurring(list(range(7)), 60)
    plan = ctx.planning.create_plan("S", "", date(2026, 12, 20), date(2026, 12, 27))
    ctx.planning.create_objective(plan.id, "O", weight=100, deadline=date(2026, 12, 25))
    data = ctx.dashboard.load(with_messages=False)
    facts = ctx.dashboard._facts(data)
    assert {"month_risk", "daily_pending_today", "objectives_pending"} <= facts.flags
    assert ctx.dashboard.load().messages


def test_no_goals_message_when_empty_and_messages_can_be_hidden(ctx):
    assert ctx.dashboard.load().messages[0].category == "no_goals"
    ctx.settings.set("show_messages", False)
    assert ctx.dashboard.load().messages == []


def test_dashboard_never_blocks_with_bad_performance(ctx, clock):
    ctx.goals.create_recurring(list(range(7)), 600)
    d = ctx.dashboard.load()
    assert d.today_status.value == "em_andamento"
    # nenhuma operação do sistema é bloqueada por desempenho ruim
    ctx.study.start()
    ctx.projects.create_project("P", "", date(2026, 12, 1))


def test_dashboard_data_complete(ctx, clock, study):
    ctx.goals.create_monthly(2026, 12, 600)
    ctx.goals.create_recurring(0, 60)
    p = ctx.projects.create_project("Em curso", "", date(2026, 12, 1), date(2026, 12, 9),
                                    __import__("app.domain.models", fromlist=["ProjectStatus"]).ProjectStatus.EM_ANDAMENTO)
    study(90)
    d = ctx.dashboard.load()
    assert d.studied_today == 5400 and d.studied_month == 5400
    assert d.monthly.remaining_seconds == 600 * 60 - 5400 and d.monthly.required_daily_seconds
    assert len(d.last_days) == 14 and d.running_projects[0][0].id == p.id
    assert d.deadlines[0].kind == "projeto" and d.evaluation is not None


# ------------------------------------------------------------------ relatórios
@pytest.fixture
def populated(ctx, clock, study):
    ctx.goals.create_recurring(list(range(7)), 30)
    ctx.goals.create_monthly(2026, 12, 600)
    p = ctx.projects.create_project("Proj", "d", date(2026, 12, 1), date(2026, 12, 31))
    f = ctx.projects.create_folder(p.id, "src")
    r = ctx.projects.create_requirement(p.id, "R1", folder_id=f.id, due_date=date(2026, 12, 20))
    ctx.projects.complete_requirement(r.id)
    plan = ctx.planning.create_plan("Plano", "", date(2026, 12, 7), date(2026, 12, 13))
    ctx.planning.create_objective(plan.id, "Obj ação & <teste>", weight=100, deadline=date(2026, 12, 12))
    c = ctx.academic.create_course("Curso")
    d = ctx.academic.create_discipline("Disc", c.id, schedules=[(0, "08:00", "09:00", "A1")])
    ctx.academic.create_grade(8, d.id)
    study(45, "Estudo", project_id=p.id, discipline_id=d.id)
    return ctx


@pytest.mark.parametrize("kind", ["mensal", "estudos", "categorias", "projetos", "objetivos", "cursos",
                                  "disciplinas", "notas"])
def test_every_report_builds_and_exports_pdf_and_xlsx(populated, tmp_path, kind):
    rep = populated.reports.build(kind)
    assert rep.title and rep.generated_at
    pdf = export_pdf(rep, tmp_path / f"{kind}.pdf")
    xlsx = export_xlsx(rep, tmp_path / f"{kind}.xlsx")
    assert pdf.read_bytes()[:5] == b"%PDF-" and pdf.stat().st_size > 1000
    from openpyxl import load_workbook
    wb = load_workbook(xlsx)
    assert wb["Resumo"]["A1"].value == rep.title
    assert len(wb.sheetnames) >= 1


def test_monthly_report_contents_from_real_data(populated):
    rep = populated.reports.monthly(2026, 12)
    s = dict(rep.summary)
    assert s["Tempo estudado no mês"] == "45min" and s["Meta mensal"] == "10h00"
    assert "Prévia" in rep.subtitle
    assert [t.heading for t in rep.tables][:3] == ["Critérios da avaliação", "Objetivos com prazo no mês", "Metas diárias"]
    assert rep.charts and rep.charts[0].values[6] == 0.75                           # dia 7: 45 min = 0,75 h


def test_monthly_report_uses_closed_evaluation(ctx, clock, study):
    clock.set(datetime(2026, 11, 3, 9, 0))
    ctx.goals.create_recurring(list(range(7)), 30)
    for d in range(3, 31):
        clock.set(datetime(2026, 11, d, 9, 0))
        study(30)
    clock.set(datetime(2026, 12, 2, 9, 0))
    rec = ctx.evaluation.close_month(2026, 11)
    rep = ctx.reports.monthly(2026, 11)
    assert "encerrada" in rep.subtitle and dict(rep.summary)["Nota da avaliação"] == f"{rec.score:.1f}/100"


def test_report_validation(ctx):
    with pytest.raises(ValidationError):
        ctx.reports.build("inexistente")
    with pytest.raises(ValidationError):
        ctx.reports.studies(date(2026, 12, 10), date(2026, 12, 1))


def test_empty_reports_do_not_crash(ctx, tmp_path):
    for kind in ("mensal", "estudos", "categorias", "projetos", "objetivos", "cursos", "disciplinas", "notas"):
        rep = ctx.reports.build(kind)
        export_pdf(rep, tmp_path / f"{kind}.pdf")
        export_xlsx(rep, tmp_path / f"{kind}.xlsx")


def test_no_database_export_or_import_api(ctx):
    for obj in (ctx.maintenance, ctx.reports, ctx.backup):
        assert not any(n in dir(obj) for n in ("import_data", "export_database", "export_all", "import_database"))


def test_no_online_update_or_login_code():
    root = Path(__file__).resolve().parent.parent / "app"
    text = "\n".join(p.read_text(encoding="utf-8") for p in root.rglob("*.py"))
    for forbidden in ("urllib.request", "requests.", "http.client", "socket.", "check_for_update", "QNetwork",
                      "EchoMode", "Password", "LoginPage", "authenticate", "pbkdf2", "bcrypt"):
        assert forbidden not in text, forbidden
