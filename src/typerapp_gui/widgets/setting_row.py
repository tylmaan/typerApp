"""One line of the settings: what it is called, what it may be, and the number itself."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from typerapp_gui.theme import SPACING
from typerapp_gui.widgets.number_field import NumberField
from typerapp_text.settings import SettingField


class SettingRow(QFrame):
    #: The player changed the number: the setting's key and the new value.
    changed = Signal(str, int)
    #: Up or down was pressed in the number: the setting's key and how far to move.
    navigate = Signal(str, int)
    #: The cursor came into the number: the setting's key.
    focused = Signal(str)

    def __init__(self, setting: SettingField, value: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingRow")
        self.setting = setting
        self.key = setting.key

        label = QLabel(setting.label, self)
        hint = QLabel(setting.hint, self)
        hint.setProperty("role", "muted")
        self.field = NumberField(setting.minimum, setting.maximum, self)
        self.field.set_value(value)
        suffix = QLabel(setting.suffix, self)
        suffix.setProperty("role", "muted")
        suffix.setFixedWidth(34)

        row = QHBoxLayout(self)
        row.setContentsMargins(SPACING, 4, SPACING, 4)
        row.setSpacing(SPACING)
        row.addWidget(label, 1)
        row.addWidget(hint)
        row.addWidget(self.field)
        row.addWidget(suffix)

        self.field.changed.connect(lambda value: self.changed.emit(self.key, value))
        self.field.navigate.connect(lambda dy: self.navigate.emit(self.key, dy))
        self.field.focused.connect(lambda: self.focused.emit(self.key))

    @property
    def value(self) -> int:
        return self.field.value

    def set_value(self, value: int) -> None:
        self.field.set_value(value)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """A click on the label is a click on the number: that is what the label is for."""
        self.field.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)
