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
