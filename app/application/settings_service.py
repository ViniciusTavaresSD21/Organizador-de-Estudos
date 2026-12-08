"""Preferências do usuário (persistidas na tabela settings)."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from ..domain.errors import ValidationError
from ..domain.evaluation import CRITERIA_ORDER, DEFAULT_WEIGHTS, normalize_weights
from ..persistence.settings_repo import SettingsRepository
from .events import EventBus, Topics

DEFAULTS: dict[str, Any] = {
    "font_size": 10,
    "ui_scale": 100,
    "notifications_enabled": True,
    "notify_time_goals": "20:00",
    "notify_time_deadlines": "09:00",
    "notify_time_month": "18:00",
    "deadline_alert_days": 2,
    "show_messages": True,
    "eval_weights": dict(DEFAULT_WEIGHTS),
    "recent_messages": [],
}
USER_FACING_KEYS = [k for k in DEFAULTS if k != "recent_messages"]
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class SettingsService:
    def __init__(self, repo: SettingsRepository, events: EventBus):
        self.repo = repo
        self.events = events

    def get(self, key: str) -> Any:
        raw = self.repo.get(key)
        if raw is None:
            default = DEFAULTS[key]
            return json.loads(json.dumps(default))
        try:
            return json.loads(raw)
        except ValueError:
            return DEFAULTS[key]

    def _validate(self, key: str, value: Any) -> Any:
        if key not in DEFAULTS:
            raise ValidationError(f"Configuração desconhecida: {key}")
        if key == "font_size":
            value = int(value)
            if not 8 <= value <= 22:
                raise ValidationError("O tamanho da fonte deve ficar entre 8 e 22.")
        elif key == "ui_scale":
            value = int(value)
            if not 80 <= value <= 200:
                raise ValidationError("A escala da interface deve ficar entre 80% e 200%.")
        elif key in ("notifications_enabled", "show_messages"):
            value = bool(value)
        elif key.startswith("notify_time_"):
            if not isinstance(value, str) or not _TIME_RE.match(value):
                raise ValidationError("Horário inválido. Use HH:MM.")
        elif key == "deadline_alert_days":
            value = int(value)
            if not 0 <= value <= 30:
                raise ValidationError("Antecedência de alerta deve ficar entre 0 e 30 dias.")
        elif key == "eval_weights":
            value = self._validate_weights(value)
        return value

    @staticmethod
    def _validate_weights(weights: Mapping[str, Any]) -> dict[str, float]:
        out: dict[str, float] = {}
        for k in CRITERIA_ORDER:
            try:
                v = float(weights.get(k, DEFAULTS["eval_weights"][k]))
            except (TypeError, ValueError):
                raise ValidationError("Peso de critério inválido.")
            if v < 0 or v > 100:
                raise ValidationError("Cada peso deve ficar entre 0 e 100.")
            out[k] = v
        if sum(out.values()) <= 0:
            raise ValidationError("Ao menos um critério deve ter peso maior que zero.")
        return out

    def set(self, key: str, value: Any, publish: bool = True) -> None:
        value = self._validate(key, value)
        self.repo.set(key, json.dumps(value, ensure_ascii=False))
        if publish:
            self.events.publish(Topics.SETTINGS)

    def set_many(self, values: Mapping[str, Any]) -> None:
        validated = {k: self._validate(k, v) for k, v in values.items()}   # tudo ou nada
        for k, v in validated.items():
            self.repo.set(k, json.dumps(v, ensure_ascii=False))
        self.events.publish(Topics.SETTINGS)

    def all(self) -> dict[str, Any]:
        return {k: self.get(k) for k in USER_FACING_KEYS}

    def eval_weights(self) -> dict[str, float]:
        return normalize_weights(self.get("eval_weights"))

    def restore_defaults(self) -> None:
        """Restaura configurações iniciais (não apaga dados do usuário)."""
        self.repo.delete_all()
        self.events.publish(Topics.SETTINGS)
