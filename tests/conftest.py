import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.application.context import AppContext          # noqa: E402
from app.application.study_service import StudyForm      # noqa: E402
from app.config import Paths                             # noqa: E402
from app.domain.clock import FixedClock                  # noqa: E402

START = datetime(2026, 12, 7, 9, 0, 0)    # segunda-feira


@pytest.fixture
def clock():
    return FixedClock(START)


@pytest.fixture
def ctx(tmp_path, clock):
    c = AppContext(Paths(tmp_path / "data"), clock)
    yield c
    if c.db.is_open:
        c.db.close()


@pytest.fixture
def category(ctx):
    return ctx.study.list_categories()[0]


@pytest.fixture
def study(ctx, clock, category):
    """Registra um estudo de `minutes` minutos na data atual do relógio."""
    def _study(minutes, title="Estudo", **kw):
        ctx.study.start()
        clock.advance(minutes=minutes)
        ctx.study.stop()
        return ctx.study.save(StudyForm(title, kw.pop("category_id", category.id), **kw))
    return _study
