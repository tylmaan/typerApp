"""The look of the application, defined once.

Every colour is a named token of :class:`Palette`, and the stylesheet is built from those tokens
rather than written with literal colours, so the whole interface can be recoloured from one
place. The values are the ones the terminal version uses (pitch green, joker yellow, a muted
red for what is closed), which makes the two interfaces one product, and they are the palette
the style guide of project 3 starts from.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QWidget


@dataclass(frozen=True, slots=True)
class Palette:
    background: str = "#0f1419"
    surface: str = "#161b22"
    panel: str = "#1c232c"
    border: str = "#2a323c"
    text: str = "#e6edf3"
    muted: str = "#8b949e"
    accent: str = "#2bb673"  # the green of the pitch
    accent_dim: str = "#1b6b45"
    on_accent: str = "#0f1419"
    joker: str = "#f2c744"
    danger: str = "#e06c6c"

    def color(self, token: str) -> QColor:
        return QColor(getattr(self, token))


PALETTE = Palette()

#: Corner radius and the spacing unit, so every widget rounds and breathes the same way.
RADIUS = 8
SPACING = 12

FONT_FAMILY = '"Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif'


def build_stylesheet(p: Palette = PALETTE) -> str:
    """The Qt stylesheet for the whole application."""
    return f"""
* {{
    font-family: {FONT_FAMILY};
    font-size: 14px;
    color: {p.text};
}}

QMainWindow, QWidget#root {{
    background: {p.background};
}}

QLabel {{
    background: transparent;
}}

QLabel[role="muted"] {{
    color: {p.muted};
}}

QLabel[role="title"] {{
    font-size: 20px;
    font-weight: 600;
}}

QLabel#logo {{
    color: {p.accent};
    font-size: 20px;
    font-weight: 700;
    letter-spacing: 1px;
}}

/* ------------------------------------------------------------------ header */

QFrame#header {{
    background: {p.surface};
    border-bottom: 1px solid {p.border};
}}

QLabel#demoBadge {{
    background: {p.joker};
    color: {p.on_accent};
    font-weight: 700;
    font-size: 12px;
    padding: 3px 10px;
    border-radius: {RADIUS}px;
}}

QLabel#playerName {{
    font-size: 15px;
    font-weight: 600;
    padding: 0 6px;
}}

QToolButton {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: {RADIUS}px;
    padding: 4px 10px;
    color: {p.text};
}}

QToolButton:hover {{
    border-color: {p.accent};
}}

QToolButton:pressed {{
    background: {p.accent_dim};
}}

/* ----------------------------------------------------------------- sidebar */

QFrame#sidebar {{
    background: {p.surface};
    border-right: 1px solid {p.border};
}}

QPushButton[role="nav"] {{
    background: transparent;
    border: none;
    border-radius: {RADIUS}px;
    padding: 10px 14px;
    text-align: left;
    color: {p.muted};
}}

QPushButton[role="nav"]:hover {{
    background: {p.panel};
    color: {p.text};
}}

QPushButton[role="nav"]:checked {{
    background: {p.accent_dim};
    color: {p.text};
    font-weight: 600;
}}

QPushButton[role="nav"]:focus {{
    border: 1px solid {p.accent};
}}

QPushButton[role="secondary"] {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: {RADIUS}px;
    padding: 8px 14px;
}}

QPushButton[role="secondary"]:hover {{
    border-color: {p.accent};
}}

QPushButton[role="secondary"][active="true"] {{
    border-color: {p.joker};
    color: {p.joker};
}}

/* ------------------------------------------------------------------- pages */

QFrame#card {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: {RADIUS}px;
}}

QToolTip {{
    background: {p.panel};
    color: {p.text};
    border: 1px solid {p.border};
    padding: 4px 8px;
}}

QScrollArea {{
    border: none;
    background: transparent;
}}

QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {p.border};
    border-radius: 4px;
    min-height: 30px;
}}

QScrollBar::handle:vertical:hover {{
    background: {p.accent_dim};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

/* ----------------------------------------------------------- matchday page */

QLabel#countdown {{
    font-weight: 600;
}}

QLabel#countdown[state="soon"] {{
    color: {p.joker};
}}

QLabel#countdown[state="urgent"], QLabel#countdown[state="closed"] {{
    color: {p.danger};
}}

QFrame#matchRow {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: {RADIUS}px;
}}

QFrame#matchRow:hover {{
    border-color: {p.accent_dim};
}}

QFrame#matchRow[active="true"] {{
    border-color: {p.accent};
}}

QFrame#scoreField {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: 6px;
}}

QFrame#scoreField:focus {{
    border: 2px solid {p.accent};
    background: {p.accent_dim};
}}

QFrame#scoreField[state="locked"] {{
    background: transparent;
}}

QFrame#scoreField QLabel {{
    font-size: 17px;
    font-weight: 700;
}}

QFrame#scoreField[state="locked"] QLabel {{
    color: {p.muted};
}}

QFrame#scoreField QToolButton {{
    background: transparent;
    border: none;
    padding: 0;
    font-size: 10px;
    color: {p.muted};
}}

QFrame#scoreField QToolButton:hover {{
    color: {p.accent};
}}

QLabel#statusChip {{
    background: {p.panel};
    border-radius: 9px;
    padding: 2px 10px;
    font-size: 12px;
    font-weight: 600;
}}

QLabel#statusChip[state="scheduled"] {{
    color: {p.muted};
}}

QLabel#statusChip[state="live"] {{
    color: {p.joker};
}}

QLabel#statusChip[state="finished"] {{
    color: {p.accent};
}}

QLabel#statusChip[state="void"] {{
    color: {p.danger};
}}

QLabel#resultScore {{
    color: {p.accent};
    font-weight: 700;
}}

QLabel#points {{
    color: {p.joker};
    font-weight: 700;
}}

QLabel#savedMark {{
    color: {p.accent};
}}

QPushButton#jokerButton {{
    background: transparent;
    border: none;
    border-radius: {RADIUS}px;
    font-size: 20px;
    color: {p.muted};
}}

QPushButton#jokerButton:hover:enabled {{
    color: {p.joker};
    background: {p.panel};
}}

QPushButton#jokerButton[joker="true"] {{
    color: {p.joker};
}}

QPushButton#jokerButton:disabled {{
    color: {p.border};
}}

QPushButton#jokerButton[joker="true"]:disabled {{
    color: {p.joker};
}}

/* ----------------------------------------------------------- ranking, profile */

QFrame#rankingRow, QFrame#profileLine {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: {RADIUS}px;
}}

QFrame#rankingRow:hover, QFrame#profileLine:hover {{
    border-color: {p.accent_dim};
}}

QFrame#rankingRow:focus, QFrame#profileLine:focus {{
    border: 2px solid {p.accent};
}}

QFrame#rankingRow[me="true"] {{
    background: {p.panel};
    border-color: {p.accent_dim};
}}

QLabel#rankPosition {{
    color: {p.muted};
    font-size: 18px;
    font-weight: 700;
}}

QLabel#rankPosition[leader="true"] {{
    color: {p.joker};
}}

QLabel#rankName, QLabel#lineNumber {{
    font-size: 15px;
    font-weight: 600;
}}

QLabel#rankYou {{
    background: {p.accent_dim};
    border-radius: 8px;
    padding: 1px 8px;
    font-size: 11px;
    font-weight: 600;
}}

QLabel#rankMove {{
    color: {p.muted};
    font-weight: 700;
}}

QLabel#rankMove[state="up"] {{
    color: {p.accent};
}}

QLabel#rankMove[state="down"] {{
    color: {p.danger};
}}

QLabel#rankPoints, QLabel#linePoints {{
    font-size: 17px;
    font-weight: 700;
}}

QLabel#linePoints {{
    color: {p.joker};
}}

QFrame#statTile {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: {RADIUS}px;
}}

QLabel#tileValue {{
    font-size: 26px;
    font-weight: 700;
}}

QLabel#tileValue[highlight="true"] {{
    color: {p.joker};
}}

/* ---------------------------------------------------------------- settings */

QLabel[role="section"] {{
    color: {p.muted};
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 1px;
}}

QFrame#settingRow {{
    background: transparent;
    border-radius: {RADIUS}px;
}}

QFrame#settingRow:hover {{
    background: {p.panel};
}}

QFrame#numberField {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: 6px;
}}

QFrame#numberField:focus {{
    border: 2px solid {p.accent};
}}

QFrame#numberField QLabel {{
    font-size: 16px;
    font-weight: 700;
}}

QFrame#numberField QToolButton {{
    background: transparent;
    border: none;
    padding: 0;
    font-size: 18px;
    color: {p.muted};
}}

QFrame#numberField QToolButton:hover {{
    color: {p.accent};
}}

QFrame#numberField QToolButton:disabled {{
    color: {p.border};
}}

QListWidget {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: {RADIUS}px;
    padding: 4px;
    outline: none;
}}

QListWidget:focus {{
    border: 2px solid {p.accent};
}}

QListWidget::item {{
    padding: 6px 10px;
    border-radius: 6px;
}}

QListWidget::item:selected {{
    background: {p.accent_dim};
    color: {p.text};
}}

QLineEdit {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 8px 10px;
    selection-background-color: {p.accent_dim};
}}

QLineEdit:focus {{
    border: 2px solid {p.accent};
}}

QPushButton[role="secondary"]:focus {{
    border-color: {p.accent};
}}

QPushButton[role="primary"], QPushButton[role="danger"] {{
    border-radius: {RADIUS}px;
    padding: 8px 18px;
    font-weight: 600;
}}

QPushButton[role="primary"] {{
    background: {p.accent};
    border: 1px solid {p.accent};
    color: {p.on_accent};
}}

QPushButton[role="primary"]:hover, QPushButton[role="primary"]:focus {{
    border: 2px solid {p.text};
}}

QPushButton[role="danger"] {{
    background: transparent;
    border: 1px solid {p.danger};
    color: {p.danger};
}}

QPushButton[role="danger"]:hover, QPushButton[role="danger"]:focus {{
    background: {p.danger};
    color: {p.on_accent};
}}

QDialog#dialog {{
    background: {p.surface};
    border: 1px solid {p.accent_dim};
}}

QLabel#keys {{
    color: {p.accent};
    font-weight: 600;
}}

QFrame#toast {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-left: 4px solid {p.accent};
    border-radius: {RADIUS}px;
}}

QFrame#toast[kind="warning"] {{
    border-left-color: {p.joker};
}}

QMenu {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: {RADIUS}px;
    padding: 6px;
}}

QMenu::item {{
    padding: 6px 18px;
    border-radius: 6px;
}}

QMenu::item:selected {{
    background: {p.accent_dim};
}}

QMenu::item:disabled {{
    color: {p.muted};
    background: transparent;
}}
"""


def apply_theme(app: QApplication, palette: Palette = PALETTE) -> None:
    """Fusion draws the same everywhere, so the stylesheet is all that decides the look."""
    app.setStyle("Fusion")
    app.setStyleSheet(build_stylesheet(palette))


def set_property(widget: QWidget, name: str, value: object) -> None:
    """Change a property the stylesheet looks at, and make Qt apply the style again.

    Qt reads a dynamic property when a widget is polished and not afterwards, so a changed value
    has no effect until the widget is polished once more.
    """
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
