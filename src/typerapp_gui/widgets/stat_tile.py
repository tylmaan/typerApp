"""A number with a caption under it, for the figures at the top of the profile."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from typerapp_gui.theme import set_property


class StatTile(QFrame):
    def __init__(self, caption: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statTile")
        self.caption = caption
        self._value = QLabel("—", self)
        self._value.setObjectName("tileValue")
        self._caption = QLabel(caption, self)
        self._caption.setProperty("role", "muted")

        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 12)
        column.setSpacing(2)
        column.addWidget(self._value, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(self._caption, 0, Qt.AlignmentFlag.AlignLeft)

    @property
    def value(self) -> str:
        return self._value.text()

    def set_value(self, text: str) -> None:
        self._value.setText(text)

    def set_highlight(self, on: bool) -> None:
        """Colour the number, for the one that is worth noticing (first place)."""
        set_property(self._value, "highlight", on)
