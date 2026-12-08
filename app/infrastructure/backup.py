"""Backup automático diário, retenção, verificação de integridade e restauração.

Proteções aplicadas aos backups:
  * cópia feita com a API de backup do SQLite (consistente mesmo com o app aberto);
  * escrita em arquivo temporário + ``os.replace`` (nunca deixa cópia pela metade);
  * ``PRAGMA integrity_check`` na cópia antes de aceitá-la;
  * SHA-256 de cada arquivo em um manifesto (detecta adulteração/corrupção);
  * arquivo marcado como somente leitura;
  * nomes únicos com data/hora: nunca sobrescreve cópias anteriores;
  * a retenção só remove cópias antigas DEPOIS de uma nova cópia válida.
Os arquivos NÃO são criptografados (a versão 1 não possui senha).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from ..config import BACKUP_RETENTION, SAFETY_RETENTION
from ..domain.clock import Clock, SystemClock
from ..domain.errors import BackupError

log = logging.getLogger(__name__)

NAME_RE = re.compile(r"^backup_\d{4}-\d{2}-\d{2}_\d{6}(_\d+)?\.db$")
RETRY_AFTER_FAILURE = timedelta(minutes=30)


@dataclass
class BackupRecord:
    file: str
    created_at: datetime
    size: int
    sha256: str
    integrity: str


@dataclass
class BackupResult:
    ok: bool
    message: str
    at: datetime
    file: Optional[str] = None


@dataclass
class BackupStatus:
    last_success_at: Optional[datetime]
    last_result: Optional[str]          # 'ok' | 'failed' | None
    last_message: str
    count: int
    total_bytes: int
    location: str
    due: bool
    failures: list = field(default_factory=list)


def _writable(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    except OSError:
        pass


def _readonly(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IREAD)
    except OSError:
        log.warning("Não foi possível marcar %s como somente leitura", path)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check_file_integrity(path: Path) -> tuple[bool, str]:
    """Abre o arquivo somente leitura e roda integrity_check."""
    try:
        uri = f"file:{Path(path).as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            rows = [r[0] for r in conn.execute("PRAGMA integrity_check").fetchall()]
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version < 1:
                return False, "arquivo não é um banco do Organizador de Estudos"
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, str(exc)
    return (rows == ["ok"]), ("ok" if rows == ["ok"] else "; ".join(rows[:5]))


class BackupManager:
    def __init__(self, db_path: Path, backup_dir: Path, safety_dir: Optional[Path] = None,
                 clock: Optional[Clock] = None, retention: int = BACKUP_RETENTION,
                 safety_retention: int = SAFETY_RETENTION):
        self.db_path = Path(db_path)
        self.backup_dir = Path(backup_dir)
        self.safety_dir = Path(safety_dir) if safety_dir else self.backup_dir / "seguranca"
        self.clock = clock or SystemClock()
        self.retention = retention
        self.safety_retention = safety_retention

    # ------------------------------------------------------------- arquivos aux.
    @property
    def manifest_path(self) -> Path:
        return self.backup_dir / "backups_manifest.json"

    @property
    def log_path(self) -> Path:
        return self.backup_dir / "backup_log.jsonl"

    def _read_manifest(self) -> dict:
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_manifest(self, data: dict) -> None:
        tmp = self.manifest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.manifest_path)

    def _log(self, ok: bool, message: str, file: Optional[str] = None) -> None:
        entry = {"at": self.clock.now().isoformat(timespec="seconds"), "ok": ok,
                 "file": file, "message": message}
        try:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("Não foi possível gravar o log de backup")

    def _read_log(self) -> list[dict]:
        try:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    # --------------------------------------------------------------------- cópia
    def _copy_database(self, target: Path) -> tuple[bool, str]:
        """Copia o banco ativo para `target` com a API de backup e valida."""
        if not self.db_path.exists():
            raise BackupError("O arquivo do banco de dados não foi encontrado.")
        src = sqlite3.connect(str(self.db_path), timeout=15)
        dst = sqlite3.connect(str(target))
        try:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")   # arquivo único, sem -wal/-shm
            rows = [r[0] for r in dst.execute("PRAGMA integrity_check").fetchall()]
        finally:
            dst.close()
            src.close()
        return rows == ["ok"], ("ok" if rows == ["ok"] else "; ".join(rows[:5]))

    def _unique_name(self, directory: Path, prefix: str, now: datetime) -> str:
        base = f"{prefix}_{now.strftime('%Y-%m-%d_%H%M%S')}"
        name, n = f"{base}.db", 1
        while (directory / name).exists():
            n += 1
            name = f"{base}_{n}.db"
        return name

    def create_backup(self) -> BackupResult:
        """Cria uma cópia. Nunca propaga exceção: falhas viram BackupResult(ok=False)."""
        now = self.clock.now()
        tmp: Optional[Path] = None
        try:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            name = self._unique_name(self.backup_dir, "backup", now)
            tmp = self.backup_dir / (name + ".tmp")
            final = self.backup_dir / name
            ok, msg = self._copy_database(tmp)
            if not ok:
                raise BackupError(f"Cópia inválida: {msg}")
            os.replace(tmp, final)
            tmp = None
            _readonly(final)
            manifest = self._read_manifest()
            manifest[name] = {"created_at": now.isoformat(timespec="seconds"),
                              "size": final.stat().st_size, "sha256": _sha256(final),
                              "integrity": "ok"}
            self._write_manifest(manifest)
            self._log(True, "Backup concluído", name)
            self.apply_retention()
            return BackupResult(True, "Backup concluído", now, name)
        except Exception as exc:    # noqa: BLE001 — falha de backup não pode derrubar o app
            log.exception("Falha no backup")
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            self._log(False, f"{type(exc).__name__}: {exc}")
            return BackupResult(False, f"Backup não realizado: {exc}", now)

    # ---------------------------------------------------------------- agenda diária
    def is_due(self) -> bool:
        """Há backup pendente? (nenhum sucesso hoje e sem falha muito recente)."""
        now = self.clock.now()
        entries = self._read_log()
        for e in reversed(entries):
            try:
                at = datetime.fromisoformat(e["at"])
            except (KeyError, ValueError):
                continue
            if e.get("ok") and at.date() == now.date():
                return False
            if not e.get("ok") and at.date() == now.date() and now - at < RETRY_AFTER_FAILURE:
                return False
            if e.get("ok") and at.date() < now.date():
                break
        last = self.last_success()
        return not (last and last.date() == now.date())

    def ensure_daily_backup(self) -> Optional[BackupResult]:
        """Executa o backup do dia se estiver pendente (inclui o 'atrasado' por PC desligado)."""
        if not self.is_due():
            return None
        return self.create_backup()

    def last_success(self) -> Optional[datetime]:
        times = []
        for r in self.list_backups():
            times.append(r.created_at)
        return max(times) if times else None

    # ---------------------------------------------------------------- listagem
    def _backup_files(self) -> list[Path]:
        if not self.backup_dir.exists():
            return []
        return sorted((p for p in self.backup_dir.iterdir() if NAME_RE.match(p.name)),
                      key=lambda p: p.name)

    def list_backups(self) -> list[BackupRecord]:
        manifest = self._read_manifest()
        out: list[BackupRecord] = []
        for p in self._backup_files():
            meta = manifest.get(p.name)
            if meta:
                try:
                    created = datetime.fromisoformat(meta["created_at"])
                except (KeyError, ValueError):
                    created = datetime.fromtimestamp(p.stat().st_mtime)
                out.append(BackupRecord(p.name, created, p.stat().st_size,
                                        meta.get("sha256", ""), meta.get("integrity", "?")))
            else:
                out.append(BackupRecord(p.name, datetime.fromtimestamp(p.stat().st_mtime),
                                        p.stat().st_size, "", "sem registro"))
        out.sort(key=lambda r: r.file, reverse=True)
        return out

    def apply_retention(self) -> list[str]:
        removed: list[str] = []
        files = self._backup_files()
        excess = len(files) - self.retention
        if excess <= 0:
            return removed
        manifest = self._read_manifest()
        for p in files[:excess]:                 # os mais antigos
            try:
                _writable(p)
                p.unlink()
                manifest.pop(p.name, None)
                removed.append(p.name)
            except OSError:
                log.exception("Não foi possível remover backup antigo %s", p)
        self._write_manifest(manifest)
        if removed:
            self._log(True, f"Retenção: {len(removed)} cópia(s) antiga(s) removida(s)")
        return removed

    # ------------------------------------------------------------- verificação
    def verify(self, file_name: str) -> tuple[bool, str]:
        path = self.backup_dir / Path(file_name).name      # sem path traversal
        if not NAME_RE.match(path.name) or not path.exists():
            return False, "Arquivo de backup não encontrado."
        meta = self._read_manifest().get(path.name)
        if meta and meta.get("sha256") and _sha256(path) != meta["sha256"]:
            return False, "O arquivo foi alterado ou corrompido (SHA-256 não confere)."
        ok, msg = check_file_integrity(path)
        if not ok:
            return False, f"Falha na verificação de integridade: {msg}"
        return True, "ok" if meta else "ok (sem registro no manifesto)"

    def verify_all(self) -> dict[str, tuple[bool, str]]:
        return {r.file: self.verify(r.file) for r in self.list_backups()}

    def latest_valid_backup(self) -> Optional[str]:
        for r in self.list_backups():
            if self.verify(r.file)[0]:
                return r.file
        return None

    # --------------------------------------------------------------------- status
    def status(self) -> BackupStatus:
        records = self.list_backups()
        entries = self._read_log()
        failures = [e for e in entries if not e.get("ok")][-20:][::-1]
        last_entry = next((e for e in reversed(entries) if "Retenção" not in e.get("message", "")), None)
        last_ok = max((r.created_at for r in records), default=None)
        return BackupStatus(
            last_success_at=last_ok,
            last_result=None if last_entry is None else ("ok" if last_entry.get("ok") else "failed"),
            last_message=last_entry.get("message", "") if last_entry else "Nenhum backup realizado ainda.",
            count=len(records),
            total_bytes=sum(r.size for r in records),
            location=str(self.backup_dir),
            due=self.is_due(),
            failures=failures,
        )

    # --------------------------------------------------------- cópias de segurança
    def safety_copy(self, label: str) -> Optional[Path]:
        """Cópia extra antes de operações destrutivas (restaurar, limpar, migrar)."""
        if not self.db_path.exists() or self.db_path.stat().st_size == 0:
            return None
        self.safety_dir.mkdir(parents=True, exist_ok=True)
        name = self._unique_name(self.safety_dir, label, self.clock.now())
        target = self.safety_dir / name
        ok, msg = self._copy_database(target)
        if not ok:
            target.unlink(missing_ok=True)
            raise BackupError(f"Não foi possível criar a cópia de segurança: {msg}")
        _readonly(target)
        files = sorted(self.safety_dir.glob("*.db"), key=lambda p: p.stat().st_mtime)
        for old in files[:-self.safety_retention] if len(files) > self.safety_retention else []:
            _writable(old)
            old.unlink(missing_ok=True)
        return target

    # ------------------------------------------------------------------ restauração
    def restore(self, file_name: str, db=None) -> Optional[Path]:
        """Restaura um backup verificado. Guarda antes uma cópia do banco atual.

        `db` (opcional) é o objeto Database aberto: é fechado e reaberto aqui.
        Retorna o caminho da cópia de segurança do estado anterior."""
        path = self.backup_dir / Path(file_name).name
        ok, msg = self.verify(path.name)
        if not ok:
            raise BackupError(f"Backup inválido, restauração cancelada: {msg}")
        safety = self.safety_copy("pre_restauracao")
        if db is not None:
            db.close()
        tmp = self.db_path.with_name(self.db_path.name + ".restore.tmp")
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, tmp)
            _writable(tmp)
            ok, msg = check_file_integrity(tmp)
            if not ok:
                raise BackupError(f"Falha ao validar a cópia restaurada: {msg}")
            for suffix in ("-wal", "-shm"):
                Path(str(self.db_path) + suffix).unlink(missing_ok=True)
            os.replace(tmp, self.db_path)
        except Exception:
            tmp.unlink(missing_ok=True)
            if db is not None:
                db.open()       # mantém o app utilizável com os dados anteriores
            raise
        if db is not None:
            db.open()
        self._log(True, f"Restauração concluída a partir de {path.name}", path.name)
        return safety
