from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Optional

from ..domain.dates import dt2s, s2dt
from ..domain.models import MonthlyEvaluationRecord
from .base import Repository


def _rec(r: sqlite3.Row) -> MonthlyEvaluationRecord:
    return MonthlyEvaluationRecord(
        r["id"], r["year"], r["month"], float(r["score"]), r["classification"],
        bool(r["monthly_goal_completed"]), r["formula_version"], json.loads(r["criteria_json"]),
        json.loads(r["data_json"]), s2dt(r["closed_at"]))


class EvaluationRepository(Repository):
    def insert(self, year: int, month: int, score: float, classification: str, goal_completed: bool,
               formula_version: str, criteria: list, data: dict, closed_at: datetime) -> int:
        return self.db.execute(
            "INSERT INTO monthly_evaluations (year, month, score, classification, monthly_goal_completed, "
            "formula_version, criteria_json, data_json, closed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (year, month, score, classification, int(goal_completed), formula_version,
             json.dumps(criteria, ensure_ascii=False), json.dumps(data, ensure_ascii=False),
             dt2s(closed_at))).lastrowid

    def get(self, year: int, month: int) -> Optional[MonthlyEvaluationRecord]:
        r = self.db.query_one("SELECT * FROM monthly_evaluations WHERE year = ? AND month = ?", (year, month))
        return _rec(r) if r else None

    def list_year(self, year: int) -> list[MonthlyEvaluationRecord]:
        return [_rec(r) for r in self.db.query_all(
            "SELECT * FROM monthly_evaluations WHERE year = ? ORDER BY month", (year,))]

    def list_all(self) -> list[MonthlyEvaluationRecord]:
        return [_rec(r) for r in self.db.query_all("SELECT * FROM monthly_evaluations ORDER BY year, month")]

    def years(self) -> list[int]:
        return [r[0] for r in self.db.query_all("SELECT DISTINCT year FROM monthly_evaluations ORDER BY year")]
