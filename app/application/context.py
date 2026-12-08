"""Raiz de composição: cria e conecta repositórios e serviços."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from ..config import Paths
from ..domain.clock import Clock, SystemClock
from ..infrastructure.backup import BackupManager, BackupResult
from ..infrastructure.database import Database
from ..persistence.academic_repo import AcademicRepository
from ..persistence.evaluation_repo import EvaluationRepository
from ..persistence.goal_repo import GoalRepository
from ..persistence.notification_repo import NotificationRepository
from ..persistence.plan_repo import PlanRepository
from ..persistence.project_repo import ProjectRepository
from ..persistence.settings_repo import SettingsRepository
from ..persistence.study_repo import StudyRepository
from .academic_service import AcademicService
from .calendar_service import CalendarService
from .dashboard_service import DashboardService
from .evaluation_service import EvaluationService
from .events import EventBus
from .goal_service import GoalService
from .maintenance_service import MaintenanceService
from .notification_service import NotificationService
from .planning_service import PlanningService
from .project_service import ProjectService
from .report_service import ReportService
from .settings_service import SettingsService
from .study_service import StudyService

log = logging.getLogger(__name__)


@dataclass
class StartupReport:
    recovered_session: bool = False
    expired_objectives: int = 0
    closed_months: int = 0
    backup: Optional[BackupResult] = None
    errors: Optional[list] = None


class AppContext:
    def __init__(self, paths: Paths, clock: Optional[Clock] = None):
        self.paths = paths
        self.clock = clock or SystemClock()
        paths.ensure()
        self.events = EventBus()
        self.backup = BackupManager(paths.db_path, paths.backup_dir, paths.safety_dir, self.clock)
        self.db = Database(paths.db_path, pre_migrate=lambda _p: self.backup.safety_copy("pre_migracao"))
        self.db.open()

        study_repo, project_repo = StudyRepository(self.db), ProjectRepository(self.db)
        goal_repo, plan_repo = GoalRepository(self.db), PlanRepository(self.db)
        eval_repo, academic_repo = EvaluationRepository(self.db), AcademicRepository(self.db)
        notif_repo, settings_repo = NotificationRepository(self.db), SettingsRepository(self.db)

        self.settings = SettingsService(settings_repo, self.events)
        self.study = StudyService(self.db, study_repo, project_repo, academic_repo, self.clock, self.events)
        self.projects = ProjectService(self.db, project_repo, self.clock, self.events)
        self.goals = GoalService(self.db, goal_repo, study_repo, self.clock, self.events)
        self.planning = PlanningService(self.db, plan_repo, self.clock, self.events)
        self.academic = AcademicService(self.db, academic_repo, self.clock, self.events)
        self.evaluation = EvaluationService(self.db, eval_repo, self.goals, goal_repo, study_repo, plan_repo,
                                            self.settings, self.clock, self.events)
        self.calendar = CalendarService(self.goals, study_repo, plan_repo, project_repo, self.clock)
        self.dashboard = DashboardService(self.goals, study_repo, plan_repo, project_repo, self.projects,
                                          self.evaluation, self.settings, self.clock)
        self.notifications = NotificationService(notif_repo, self.goals, plan_repo, project_repo, self.settings,
                                                 self.clock, self.events)
        self.reports = ReportService(study_repo, self.goals, plan_repo, project_repo, self.projects, academic_repo,
                                     self.evaluation, self.clock)
        self.maintenance = MaintenanceService(self.db, self.backup, paths, self.settings, self.events)

    def startup(self) -> StartupReport:
        """Rotinas de abertura. Cada etapa é isolada: uma falha não impede as demais."""
        rep = StartupReport(errors=[])

        def step(name, fn):
            try:
                return fn()
            except Exception as exc:        # noqa: BLE001
                log.exception("Falha na etapa de inicialização: %s", name)
                rep.errors.append(f"{name}: {exc}")
                return None

        rep.recovered_session = bool(step("sessão pendente", self.study.recover_on_startup))
        rep.expired_objectives = step("objetivos vencidos", self.planning.expire_overdue) or 0
        rep.closed_months = len(step("avaliações mensais", self.evaluation.close_due_months) or [])
        rep.backup = step("backup diário", self.maintenance.run_daily_backup)
        return rep

    def periodic_tick(self) -> None:
        """Chamado pela interface a cada minuto (aberto/minimizado)."""
        self.planning.expire_overdue()
        self.evaluation.close_due_months()
        self.maintenance.run_daily_backup()

    def shutdown(self) -> None:
        try:
            self.study.on_app_closing()
        except Exception:       # noqa: BLE001
            log.exception("Falha ao salvar a sessão ao fechar")
        self.db.close()
