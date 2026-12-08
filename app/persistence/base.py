"""Base dos repositórios: única camada que escreve SQL."""
from __future__ import annotations

from datetime import date
from typing import Optional

from ..domain.dates import d2s
from ..infrastructure.database import Database


class Repository:
    def __init__(self, db: Database):
        self.db = db


def date_param(value: Optional[date]) -> Optional[str]:
    return d2s(value)
