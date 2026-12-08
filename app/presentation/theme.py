"""Temas (verde e azul) e folha de estilo. O tema escolhido não é persistido (requisito)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    key: str
    name: str
    bg: str
    sidebar: str
    surface: str
    surface2: str
    border: str
    text: str
    muted: str
    accent: str
    accent_dark: str
    on_accent: str
    good: str
    bad: str
    warn: str
    info: str
    neutral: str


GREEN = Palette("verde", "Verde", bg="#0e1d15", sidebar="#0a1710", surface="#15281d", surface2="#1c3426",
                border="#2b4d3a", text="#e8f5ec", muted="#8fb39c", accent="#6ee7a0", accent_dark="#2fae6a",
                on_accent="#06210f", good="#6ee7a0", bad="#ff7b7b", warn="#fbbf24", info="#7cc4ff",
                neutral="#34503f")
BLUE = Palette("azul", "Azul", bg="#0b1626", sidebar="#08111e", surface="#12233b", surface2="#1a3254",
               border="#2a4670", text="#e8f0fb", muted="#94acc9", accent="#7cc0ff", accent_dark="#3b8fe0",
               on_accent="#04172b", good="#6ee7a0", bad="#ff7b7b", warn="#fbbf24", info="#a5b4fc",
               neutral="#2f4a73")
PALETTES = {"verde": GREEN, "azul": BLUE}

_current = GREEN


def current() -> Palette:
    return _current


def set_current(key: str) -> Palette:
    global _current
    _current = PALETTES[key]
    return _current


def build_qss(p: Palette, font_pt: float, scale: float) -> str:
    def s(n: float) -> int:
        return max(1, round(n * scale))

    r = s(10)
    return f"""
* {{ font-family: "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans", sans-serif; font-size: {font_pt:.1f}pt; }}
QWidget {{ color: {p.text}; background: transparent; }}
QMainWindow, QDialog, QStackedWidget#pages, QWidget#pageRoot {{ background: {p.bg}; }}
QToolTip {{ background: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; padding: {s(5)}px; }}

QFrame#sidebar {{ background: {p.sidebar}; border-right: 1px solid {p.border}; }}
QLabel#brand {{ font-size: {font_pt * 1.25:.1f}pt; font-weight: 700; color: {p.accent}; }}
QPushButton[nav="true"] {{ text-align: left; padding: {s(9)}px {s(14)}px; border: none; border-radius: {s(8)}px;
    color: {p.muted}; background: transparent; }}
QPushButton[nav="true"]:hover {{ background: {p.surface}; color: {p.text}; }}
QPushButton[nav="true"][active="true"] {{ background: {p.surface2}; color: {p.accent}; font-weight: 600; }}

QFrame[card="true"] {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: {r}px; }}
QFrame[card="true"][flat="true"] {{ background: {p.surface2}; }}
QLabel[role="h1"] {{ font-size: {font_pt * 1.7:.1f}pt; font-weight: 700; }}
QLabel[role="h2"] {{ font-size: {font_pt * 1.2:.1f}pt; font-weight: 600; }}
QLabel[role="muted"] {{ color: {p.muted}; }}
QLabel[role="big"] {{ font-size: {font_pt * 2.4:.1f}pt; font-weight: 700; color: {p.accent}; }}
QLabel[role="clock"] {{ font-size: {font_pt * 4.2:.1f}pt; font-weight: 700; color: {p.accent}; font-family: "Consolas", "DejaVu Sans Mono", monospace; }}
QLabel[badge="good"] {{ background: {p.good}; color: {p.on_accent}; border-radius: {s(9)}px; padding: {s(2)}px {s(9)}px; font-weight: 600; }}
QLabel[badge="bad"] {{ background: {p.bad}; color: #2b0707; border-radius: {s(9)}px; padding: {s(2)}px {s(9)}px; font-weight: 600; }}
QLabel[badge="warn"] {{ background: {p.warn}; color: #2b2005; border-radius: {s(9)}px; padding: {s(2)}px {s(9)}px; font-weight: 600; }}
QLabel[badge="info"] {{ background: {p.info}; color: #071426; border-radius: {s(9)}px; padding: {s(2)}px {s(9)}px; font-weight: 600; }}
QLabel[badge="neutral"] {{ background: {p.neutral}; color: {p.text}; border-radius: {s(9)}px; padding: {s(2)}px {s(9)}px; }}

QPushButton {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: {s(8)}px; padding: {s(7)}px {s(14)}px; }}
QPushButton:hover {{ border-color: {p.accent}; }}
QPushButton:pressed {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.muted}; background: {p.surface}; border-color: {p.surface2}; }}
QPushButton[variant="primary"] {{ background: {p.accent}; color: {p.on_accent}; border: 1px solid {p.accent}; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {p.accent_dark}; border-color: {p.accent_dark}; color: white; }}
QPushButton[variant="primary"]:disabled {{ background: {p.surface2}; color: {p.muted}; border-color: {p.border}; }}
QPushButton[variant="danger"] {{ background: transparent; color: {p.bad}; border: 1px solid {p.bad}; }}
QPushButton[variant="danger"]:hover {{ background: {p.bad}; color: #2b0707; }}
QPushButton[variant="ghost"] {{ background: transparent; border: 1px solid transparent; color: {p.muted}; }}
QPushButton[variant="ghost"]:hover {{ color: {p.text}; border-color: {p.border}; }}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit {{
    background: {p.bg}; border: 1px solid {p.border}; border-radius: {s(7)}px; padding: {s(6)}px {s(9)}px;
    selection-background-color: {p.accent_dark}; selection-color: white; }}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QDoubleSpinBox:focus {{ border-color: {p.accent}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDateEdit:disabled {{ color: {p.muted}; }}
QComboBox::drop-down {{ border: none; width: {s(22)}px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border}; selection-background-color: {p.surface2};
    selection-color: {p.accent}; outline: none; }}
QCalendarWidget QWidget {{ background: {p.surface}; }}
QCalendarWidget QAbstractItemView {{ selection-background-color: {p.accent_dark}; }}

QTableWidget, QTreeWidget, QListWidget, QTableView {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: {s(8)}px;
    gridline-color: {p.border}; alternate-background-color: {p.surface2}; outline: none; }}
QTableWidget::item, QTreeWidget::item, QListWidget::item {{ padding: {s(5)}px; }}
QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected {{ background: {p.surface2}; color: {p.accent}; }}
QHeaderView::section {{ background: {p.surface2}; color: {p.muted}; border: none; border-bottom: 1px solid {p.border};
    padding: {s(7)}px; font-weight: 600; }}
QScrollBar:vertical {{ background: transparent; width: {s(11)}px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: {s(5)}px; min-height: {s(30)}px; }}
QScrollBar::handle:vertical:hover {{ background: {p.accent_dark}; }}
QScrollBar:horizontal {{ background: transparent; height: {s(11)}px; }}
QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: {s(5)}px; min-width: {s(30)}px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollArea {{ border: none; }}

QTabWidget::pane {{ border: 1px solid {p.border}; border-radius: {s(8)}px; top: -1px; background: {p.surface}; }}
QTabBar::tab {{ background: transparent; color: {p.muted}; padding: {s(8)}px {s(18)}px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {p.accent}; border-bottom: 2px solid {p.accent}; }}
QTabBar::tab:hover {{ color: {p.text}; }}
QGroupBox {{ border: 1px solid {p.border}; border-radius: {s(8)}px; margin-top: {s(14)}px; padding: {s(12)}px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: {s(12)}px; padding: 0 {s(6)}px; color: {p.accent}; font-weight: 600; }}
QCheckBox, QRadioButton {{ spacing: {s(8)}px; }}
QCheckBox::indicator {{ width: {s(17)}px; height: {s(17)}px; border: 1px solid {p.border}; border-radius: {s(4)}px; background: {p.bg}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; }}
QProgressBar {{ background: {p.bg}; border: 1px solid {p.border}; border-radius: {s(6)}px; height: {s(12)}px; text-align: center; color: {p.text}; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: {s(5)}px; }}
QMenu {{ background: {p.surface}; border: 1px solid {p.border}; padding: {s(5)}px; }}
QMenu::item {{ padding: {s(7)}px {s(20)}px; border-radius: {s(5)}px; }}
QMenu::item:selected {{ background: {p.surface2}; color: {p.accent}; }}
QMessageBox {{ background: {p.surface}; }}
QSplitter::handle {{ background: {p.border}; }}
QTextBrowser {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: {s(8)}px; }}
"""
