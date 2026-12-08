"""Regras puras do cronômetro (sem I/O).

O tempo é calculado EXCLUSIVAMENTE aqui: tempo acumulado + trecho em execução.
Pausas e o programa fechado nunca são contabilizados.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Optional

from .errors import InvalidSessionStateError
from .models import ActiveSession, SessionState

# Se o cronômetro está rodando e o "batimento" some por mais que isso, o
# computador provavelmente suspendeu/hibernou: o tempo não deve ser contado.
SLEEP_GAP_SECONDS = 120


def _gap(a: datetime, b: datetime) -> float:
    return max(0.0, (b - a).total_seconds())


def new_session(now: datetime) -> ActiveSession:
    return ActiveSession(SessionState.RUNNING, now, 0.0, now, now)


def elapsed(session: ActiveSession, now: datetime) -> float:
    total = session.accumulated_seconds
    if session.state == SessionState.RUNNING and session.running_since:
        total += _gap(session.running_since, now)
    return total


def pause(session: ActiveSession, now: datetime) -> ActiveSession:
    if session.state != SessionState.RUNNING:
        raise InvalidSessionStateError("A sessão não está em andamento.")
    return replace(session, state=SessionState.PAUSED,
                   accumulated_seconds=elapsed(session, now),
                   running_since=None, heartbeat_at=now)


def resume(session: ActiveSession, now: datetime) -> ActiveSession:
    if session.state != SessionState.PAUSED:
        raise InvalidSessionStateError("A sessão não está pausada.")
    return replace(session, state=SessionState.RUNNING, running_since=now, heartbeat_at=now)


def begin_finish(session: ActiveSession, now: datetime) -> ActiveSession:
    """Congela o tempo e marca a sessão como 'encerrando' (aguardando o formulário)."""
    if session.state == SessionState.FINISHING:
        return session
    frozen = elapsed(session, now)
    return replace(session, state=SessionState.FINISHING, accumulated_seconds=frozen,
                   running_since=None, heartbeat_at=now)


def back_to_paused(session: ActiveSession, now: datetime) -> ActiveSession:
    """Fechamento do app / formulário cancelado: vira pausada preservando o tempo."""
    if session.state == SessionState.RUNNING:
        return pause(session, now)
    if session.state == SessionState.FINISHING:
        return replace(session, state=SessionState.PAUSED, heartbeat_at=now)
    return session


def heartbeat(session: ActiveSession, now: datetime) -> tuple[ActiveSession, Optional[str]]:
    """Atualiza o batimento. Retorna (sessão, 'auto_paused' | None)."""
    if session.state == SessionState.RUNNING and session.running_since:
        if _gap(session.heartbeat_at, now) > SLEEP_GAP_SECONDS:
            # só conta até o último batimento conhecido
            counted = session.accumulated_seconds + _gap(session.running_since, session.heartbeat_at)
            return replace(session, state=SessionState.PAUSED, accumulated_seconds=counted,
                           running_since=None, heartbeat_at=now), "auto_paused"
    return replace(session, heartbeat_at=now), None


def recover_after_unexpected_exit(session: ActiveSession, now: datetime) -> ActiveSession:
    """Chamada na abertura: sessão restante vira PAUSADA sem contar o tempo fechado."""
    if session.state == SessionState.RUNNING and session.running_since:
        counted = session.accumulated_seconds + _gap(session.running_since, session.heartbeat_at)
        return replace(session, state=SessionState.PAUSED, accumulated_seconds=counted,
                       running_since=None, heartbeat_at=now)
    if session.state == SessionState.FINISHING:
        return replace(session, state=SessionState.PAUSED, heartbeat_at=now)
    return replace(session, heartbeat_at=now)
