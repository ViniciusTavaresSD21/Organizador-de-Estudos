"""Ponto de entrada do Organizador de Estudos."""
from __future__ import annotations

import logging
import sys

from .config import APP_NAME, resolve_paths
from .infrastructure.logging_setup import setup_logging


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox

    paths = resolve_paths()
    paths.ensure()
    setup_logging(paths.log_dir)
    log = logging.getLogger("organizador")
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)

    def excepthook(exc_type, exc, tb):
        log.critical("Exceção não tratada", exc_info=(exc_type, exc, tb))
        QMessageBox.critical(None, APP_NAME, f"Erro inesperado (registrado no log):\n{exc_type.__name__}: {exc}")
    sys.excepthook = excepthook

    from .application.context import AppContext
    from .infrastructure.database import DatabaseCorruptError, DatabaseTooNewError
    from .infrastructure.backup import BackupManager
    try:
        ctx = AppContext(paths)
    except DatabaseCorruptError as exc:
        log.critical("Banco corrompido: %s", exc)
        bm = BackupManager(paths.db_path, paths.backup_dir, paths.safety_dir)
        good = bm.latest_valid_backup()
        msg = (f"O banco de dados parece corrompido:\n{exc}\n\n")
        if good and QMessageBox.question(
                None, APP_NAME, msg + f"Restaurar o backup válido mais recente ({good})?") == QMessageBox.StandardButton.Yes:
            corrupt = paths.db_path.with_name("estudos_corrompido.db")
            paths.db_path.replace(corrupt)
            for s in ("-wal", "-shm"):
                paths.db_path.with_name(paths.db_path.name + s).unlink(missing_ok=True)
            import shutil
            shutil.copyfile(paths.backup_dir / good, paths.db_path)
            ctx = AppContext(paths)
        else:
            QMessageBox.critical(None, APP_NAME, msg + "Nenhum backup válido foi restaurado. O arquivo foi mantido.")
            return 2
    except DatabaseTooNewError as exc:
        QMessageBox.critical(None, APP_NAME, str(exc))
        return 2

    report = ctx.startup()
    from .presentation.main_window import MainWindow
    win = MainWindow(ctx, app)
    win.show()
    if report.backup is not None and not report.backup.ok:
        win.toast.show_message("Backup diário não realizado: " + report.backup.message, "bad", 9000)
    code = app.exec()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
