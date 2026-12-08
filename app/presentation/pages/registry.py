"""Ordem do menu lateral (cada classe define KEY e TITLE)."""
from __future__ import annotations

from .academic import CoursesPage, DisciplinesPage, GradesPage
from .calendar import CalendarPage
from .dashboard import DashboardPage
from .evaluations import AnnualPage, EvaluationsPage
from .goals import GoalsPage
from .history import HistoryPage
from .planning import PlanningPage
from .projects import ProjectsPage
from .reports import ReportsPage
from .settings import SettingsPage
from .study import StudyPage

PAGE_CLASSES: list = [DashboardPage, StudyPage, HistoryPage, ProjectsPage, CalendarPage, GoalsPage, PlanningPage,
                      EvaluationsPage, AnnualPage, CoursesPage, DisciplinesPage, GradesPage, ReportsPage, SettingsPage]
