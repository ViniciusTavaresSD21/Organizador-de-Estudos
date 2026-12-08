"""Conexão SQLite, transações aninhadas e migrações."""
from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, Optional, Sequence

from .schema import MIGRATIONS, Migration

log = logging.getLogger(__name__)


class DatabaseError(Exception):
    pass


class DatabaseCorruptError(DatabaseError):
    pass


class DatabaseTooNewError(DatabaseError):
    pass


class Database:
    """Fachada fina sobre sqlite3. Somente a camada de persistência a utiliza."""

    def __init__(self, path: Path | str,
                 migrations: Sequence[tuple[int, Migration]] = MIGRATIONS,
                 pre_migrate: Optional[Callable[[Path], object]] = None):
        self.path = Path(path)
        self._migrations = list(migrations)
        self._pre_migrate = pre_migrate
        self._lock = threading.RLock()
        self._depth = 0
        self._conn: Optional[sqlite3.Connection] = None

    # ------------------------------------------------------------- ciclo de vida
    @property
    def latest_version(self) -> int:
        return self._migrations[-1][0]

    @property
    def is_open(self) -> bool:
        return self._conn is not None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise DatabaseError("Banco de dados fechado.")
        return self._conn

    def open(self) -> "Database":
        if self._conn is not None:
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), isolation_level=None,
                               check_same_thread=False, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            try:
                conn.execute("PRAGMA foreign_keys = ON")
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA synchronous = FULL")
                conn.execute("PRAGMA busy_timeout = 15000")
                quick = conn.execute("PRAGMA quick_check").fetchone()[0]
            except sqlite3.DatabaseError as exc:
                text = str(exc).lower()
                if any(w in text for w in ("not a database", "malformed", "corrupt", "encrypted")):
                    raise DatabaseCorruptError(str(exc)) from exc
                raise
            if quick != "ok":
                raise DatabaseCorruptError(f"quick_check: {quick}")
            self._conn = conn
            self._migrate()
        except Exception:
            self._conn = None
            conn.close()
            raise
        return self

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except sqlite3.Error:
                    pass
                self._conn.close()
                self._conn = None
                self._depth = 0

    def reopen(self) -> "Database":
        self.close()
        return self.open()

    # ------------------------------------------------------------------ migração
    def schema_version(self) -> int:
        return int(self.conn.execute("PRAGMA user_version").fetchone()[0])

    def _migrate(self) -> None:
        current = self.schema_version()
        if current > self.latest_version:
            raise DatabaseTooNewError(
                f"O banco foi criado por uma versão mais nova do programa (esquema {current}).")
        pending = [m for m in self._migrations if m[0] > current]
        if not pending:
            return
        if current > 0 and self._pre_migrate:
            try:
                self._pre_migrate(self.path)       # cópia de segurança antes de migrar
            except Exception:                      # nunca impede a abertura
                log.exception("Falha ao criar cópia de segurança pré-migração")
        for number, fn in pending:
            log.info("Aplicando migração %s", number)
            try:
                fn(self.conn)
            except Exception:
                if self.conn.in_transaction:
                    self.conn.execute("ROLLBACK")
                raise
            if self.schema_version() != number:
                raise DatabaseError(f"Migração {number} não atualizou a versão do esquema.")

    # ----------------------------------------------------------------- consultas
    def execute(self, sql: str, params: Sequence = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.conn.execute(sql, params)

    def query_all(self, sql: str, params: Sequence = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: Sequence = ()) -> Optional[sqlite3.Row]:
        with self._lock:
            return self.conn.execute(sql, params).fetchone()

    def scalar(self, sql: str, params: Sequence = (), default=None):
        row = self.query_one(sql, params)
        return default if row is None or row[0] is None else row[0]

    @contextmanager
    def transaction(self) -> Iterator["Database"]:
        """Transação atômica; aninhamento usa SAVEPOINT."""
        with self._lock:
            if self._depth == 0:
                self.conn.execute("BEGIN IMMEDIATE")
                savepoint = None
            else:
                savepoint = f"sp_{self._depth}"
                self.conn.execute(f"SAVEPOINT {savepoint}")
            self._depth += 1
            try:
                yield self
            except BaseException:
                self._depth -= 1
                if savepoint:
                    self.conn.execute(f"ROLLBACK TO {savepoint}")
                    self.conn.execute(f"RELEASE {savepoint}")
                else:
                    self.conn.execute("ROLLBACK")
                raise
            else:
                self._depth -= 1
                if savepoint:
                    self.conn.execute(f"RELEASE {savepoint}")
                else:
                    self.conn.execute("COMMIT")

    def integrity_check(self) -> tuple[bool, str]:
        rows = [r[0] for r in self.query_all("PRAGMA integrity_check")]
        ok = rows == ["ok"]
        return ok, "ok" if ok else "; ".join(rows[:5])
