"""Configuração global e resolução de diretórios de dados."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Organizador de Estudos"
APP_ID = "OrganizadorDeEstudos"
VERSION = "1.0.0"

DB_FILENAME = "estudos.db"
BACKUP_RETENTION = 30          # últimas 30 cópias (requisito)
SAFETY_RETENTION = 10          # cópias de segurança (antes de restaurar/limpar/migrar)
PORTABLE_FLAG = "portable.flag"


@dataclass(frozen=True)
class Paths:
    data_dir: Path

    @property
    def db_path(self) -> Path:
        return self.data_dir / "dados" / DB_FILENAME

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def safety_dir(self) -> Path:
        return self.data_dir / "backups" / "seguranca"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure(self) -> None:
        for p in (self.db_path.parent, self.backup_dir, self.safety_dir, self.log_dir):
            p.mkdir(parents=True, exist_ok=True)


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resolve_paths() -> Paths:
    """Ordem: variável de ambiente > modo portátil > pasta de dados do usuário."""
    env = os.environ.get("ORGANIZADOR_DATA_DIR")
    if env:
        return Paths(Path(env))
    app_dir = _app_dir()
    if (app_dir / PORTABLE_FLAG).exists():
        return Paths(app_dir / "dados_portateis")
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return Paths(base / APP_ID)
