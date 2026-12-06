"""The pages the window shows. Until a page is built it is a placeholder."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from typerapp_gui.theme import SPACING


class PlaceholderPage(QWidget):
    """Stands in for a page that is not built yet, so the navigation can be tried already."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        card = QFrame(self)
        card.setObjectName("card")

        heading = QLabel(title, card)
        heading.setProperty("role", "title")
        note = QLabel("Ta część pojawi się w kolejnym etapie.", card)
        note.setProperty("role", "muted")

        inner = QVBoxLayout(card)
        inner.setContentsMargins(SPACING * 2, SPACING * 2, SPACING * 2, SPACING * 2)
        inner.addWidget(heading)
        inner.addWidget(note)
        inner.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACING * 2, SPACING * 2, SPACING * 2, SPACING * 2)
        outer.addWidget(card)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
