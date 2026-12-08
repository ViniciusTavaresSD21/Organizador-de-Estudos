"""Backup (agendamento/consulta/restauração), limpeza de dados e informações de armazenamento."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..config import Paths
from ..domain.errors import BusinessRuleError
from ..infrastructure.backup import BackupManager, BackupResult, BackupStatus
from ..infrastructure.database import Database
from ..infrastructure.schema import DEFAULT_CATEGORIES, DEFAULT_REQUIREMENT_CATEGORIES
from .events import EventBus, Topics
from .settings_service import SettingsService

CONFIRM_WORD = "LIMPAR"

# Ordem segura de remoção (filhos antes dos pais).
_USER_TABLES = ["notification_log", "monthly_evaluations", "objectives", "weekly_plans", "monthly_goals",
                "daily_goals", "active_session", "study_entries", "grades", "grading_periods",
                "class_schedules", "disciplines", "teachers", "courses", "requirement_comments",
                "requirements", "folders", "projects", "categories", "requirement_categories", "settings"]


@dataclass
class StorageInfo:
    data_dir: str
    db_path: str
    db_bytes: int
    backup_dir: str
    backup_count: int
    backup_bytes: int
    log_dir: str


class MaintenanceService:
    def __init__(self, db: Database, backup: BackupManager, paths: Paths, settings: SettingsService,
                 events: EventBus):
        self.db, self.backup, self.paths, self.settings, self.events = db, backup, paths, settings, events

    # ------------------------------------------------------------------- backup
    def run_daily_backup(self) -> Optional[BackupResult]:
        result = self.backup.ensure_daily_backup()
        if result is not None:
            self.events.publish(Topics.BACKUP)
        return result

    def backup_status(self) -> BackupStatus:
        return self.backup.status()

    def list_backups(self):
        return self.backup.list_backups()

    def verify_backups(self) -> dict:
        return self.backup.verify_all()

    def restore_backup(self, file_name: str) -> Optional[Path]:
        """Restaura um backup (a interface confirma antes). O banco é fechado e reaberto."""
        safety = self.backup.restore(file_name, self.db)
        self.events.publish(Topics.ALL)
        return safety

    # ------------------------------------------------------------------ armazenamento
    def storage_info(self) -> StorageInfo:
        st = self.backup.status()
        db_bytes = self.paths.db_path.stat().st_size if self.paths.db_path.exists() else 0
        return StorageInfo(str(self.paths.data_dir), str(self.paths.db_path), db_bytes,
                           st.location, st.count, st.total_bytes, str(self.paths.log_dir))

    # ------------------------------------------------------------------ limpeza
    def clear_all_data(self, confirmation: str) -> Path | None:
        """Apaga TODOS os dados do usuário e recria o estado inicial. Exige a palavra de confirmação
        e cria antes uma cópia de segurança (restaurável)."""
        if (confirmation or "").strip().upper() != CONFIRM_WORD:
            raise BusinessRuleError(f"Digite {CONFIRM_WORD} para confirmar a limpeza.")
        safety = self.backup.safety_copy("pre_limpeza")
        with self.db.transaction():
            self.db.execute("UPDATE maintenance_flag SET active = 1 WHERE id = 1")
            try:
                for table in _USER_TABLES:
                    self.db.execute(f"DELETE FROM {table}")
                self.db.execute("DELETE FROM sqlite_sequence")
                for name in DEFAULT_CATEGORIES:
                    self.db.execute("INSERT INTO categories (name, is_default) VALUES (?, 1)", (name,))
                for name in DEFAULT_REQUIREMENT_CATEGORIES:
                    self.db.execute("INSERT INTO requirement_categories (name, is_default) VALUES (?, 1)", (name,))
            finally:
                self.db.execute("UPDATE maintenance_flag SET active = 0 WHERE id = 1")
        self.events.publish(Topics.ALL)
        return safety

    def restore_default_settings(self) -> None:
        self.settings.restore_defaults()
