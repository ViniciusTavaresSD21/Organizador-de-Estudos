"""Barramento de eventos simples: serviços publicam, a interface assina."""
from __future__ import annotations

import logging
from typing import Callable

log = logging.getLogger(__name__)


class Topics:
    STUDY = "study"
    SESSION = "session"
    PROJECTS = "projects"
    GOALS = "goals"
    PLANNING = "planning"
    EVALUATION = "evaluation"
    ACADEMIC = "academic"
    SETTINGS = "settings"
    NOTIFICATIONS = "notifications"
    BACKUP = "backup"
    ALL = "all"


class EventBus:
    def __init__(self) -> None:
        self._subscribers: list[Callable[[str], None]] = []

    def subscribe(self, fn: Callable[[str], None]) -> None:
        self._subscribers.append(fn)

    def publish(self, topic: str) -> None:
        for fn in list(self._subscribers):
            try:
                fn(topic)
            except Exception:       # um assinante com erro não pode quebrar a operação
                log.exception("Erro em assinante do evento %s", topic)
