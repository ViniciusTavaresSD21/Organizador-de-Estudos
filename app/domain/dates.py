"""Utilitários de data/hora e formatação (puros)."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Iterator, Optional, Union

WEEKDAYS_PT = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
WEEKDAYS_SHORT = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
MONTHS_PT = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho",
             "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
MONTHS_SHORT = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


def to_date(value: Union[str, date, datetime, None]) -> Optional[date]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def d2s(value: Optional[date]) -> Optional[str]:
    return value.isoformat() if value else None


def dt2s(value: Optional[datetime]) -> Optional[str]:
    """Datetime -> texto com precisão de microssegundos (ISO)."""
    return value.isoformat(sep=" ", timespec="microseconds") if value else None


def s2dt(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, days_in_month(year, month))


def week_bounds(day: date) -> tuple[date, date]:
    """Semana de segunda a domingo."""
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)


def year_bounds(year: int) -> tuple[date, date]:
    return date(year, 1, 1), date(year, 12, 31)


def date_range(start: date, end: date) -> Iterator[date]:
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


def add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def period_bounds(kind: str, ref: date) -> tuple[date, date]:
    """kind: 'dia' | 'semana' | 'mes' | 'ano'."""
    if kind == "dia":
        return ref, ref
    if kind == "semana":
        return week_bounds(ref)
    if kind == "mes":
        return month_bounds(ref.year, ref.month)
    if kind == "ano":
        return year_bounds(ref.year)
    raise ValueError(f"Período desconhecido: {kind}")


# ---------------------------------------------------------------- formatação
def fmt_date(value: Optional[date]) -> str:
    return value.strftime("%d/%m/%Y") if value else "—"


def fmt_datetime(value: Optional[datetime]) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else "—"


def fmt_time(value: Optional[datetime]) -> str:
    return value.strftime("%H:%M") if value else "—"


def fmt_clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"


def fmt_hm(seconds: float) -> str:
    """Duração legível: '2h05', '45min', '30s'."""
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return f"{seconds}s" if seconds else "0min"
    h, m = seconds // 3600, (seconds % 3600) // 60
    if h == 0:
        return f"{m}min"
    return f"{h}h{m:02d}"


def fmt_hours(seconds: float) -> str:
    return f"{seconds / 3600:.1f} h".replace(".", ",")


def fmt_minutes(minutes: int) -> str:
    return fmt_hm(minutes * 60)


def fmt_percent(value: Optional[float]) -> str:
    return "—" if value is None else f"{value:.0f}%"
