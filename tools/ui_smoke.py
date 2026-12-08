"""Instancia a janela real (offscreen), percorre todas as telas e salva capturas em PNG.
Uso: QT_QPA_PLATFORM=offscreen python tools/ui_smoke.py <pasta_saida> [verde|azul]"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from app.application.context import AppContext
from app.config import Paths
from app.domain.clock import SystemClock
from app.presentation import theme
from app.presentation.main_window import MainWindow


def main(out: Path, theme_key: str = "verde", populate=None) -> int:
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    if populate:
        from app.domain.clock import FixedClock
        from tests.ui_data import populate as _pop
        clock = FixedClock(datetime(2026, 11, 2, 8, 0))
        ctx = AppContext(Paths(Path(tempfile.mkdtemp())), clock)
        _pop(ctx, clock)
    else:
        ctx = AppContext(Paths(Path(tempfile.mkdtemp())), SystemClock())
        ctx.startup()
    theme.set_current(theme_key)
    win = MainWindow(ctx, app)
    win.show()
    app.processEvents()
    errors = 0
    for key, page in win.pages.items():
        win.navigate(key, animate=False)
        app.processEvents()
        try:
            page.refresh()
        except Exception as exc:          # noqa: BLE001
            errors += 1
            print("ERRO em", key, repr(exc))
            import traceback; traceback.print_exc()
        app.processEvents()
        for _ in range(3):
            app.processEvents()
        win.grab().save(str(out / f"{key}.png"))
    print("telas:", list(win.pages), "erros:", errors)
    win._closing = True
    ctx.shutdown()
    return errors


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "verde",
                  populate=len(sys.argv) > 3 and sys.argv[3] == "dados"))
