from __future__ import annotations

from typing import Optional

from .base import Repository


class SettingsRepository(Repository):
    def get(self, key: str) -> Optional[str]:
        row = self.db.query_one("SELECT value FROM settings WHERE key = ?", (key,))
        return None if row is None else row["value"]

    def set(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    def all(self) -> dict[str, str]:
        return {r["key"]: r["value"] for r in self.db.query_all("SELECT key, value FROM settings")}

    def delete_all(self) -> None:
        self.db.execute("DELETE FROM settings")
