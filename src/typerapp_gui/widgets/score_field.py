"""One number of a predicted score, typed or clicked.

There is no edit mode: the field is either focused or not, and a digit typed into a focused one
simply becomes its value. That is the rule of the terminal version, so a keyboard player has the
same two keystrokes per match, and the mouse gets the same reach through the wheel and the two
small arrows that show up when the pointer is over the field.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import (
    QEnterEvent,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QFrame, QLabel, QToolButton, QWidget

from typerapp_gui.theme import set_property

#: Widest sensible score. The arrows and the wheel stop here; a digit always sets 0 to 9.
MAX_GOALS = 19

WIDTH, HEIGHT = 76, 40
ARROW_WIDTH = 18

EMPTY = "·"

#: Keys that nudge the value, with how far.
NUDGE_KEYS = {
    Qt.Key.Key_Plus: 1,
    Qt.Key.Key_Equal: 1,
    Qt.Key.Key_Minus: -1,
    Qt.Key.Key_Underscore: -1,
}

#: Arrow keys move between fields and matches, as ``(dx, dy)``.
ARROW_KEYS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}


class ScoreField(QFrame):
    #: The player changed the value: the new number.
    changed = Signal(int)
    #: A digit was typed, so the caller may move on to the next field.
    entered = Signal()
    #: The player used an arrow key: how far to move, as ``(dx, dy)``.
    navigate = Signal(int, int)
    #: The player tried to change a field that takes no changes any more.
    locked = Signal()
    #: Focus came or went, so the row around the field can show it.
    focus_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scoreField")
        self.setFixedSize(WIDTH, HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._value: int | None = None
        self._editable = True
        self._hovered = False

        self._label = QLabel(EMPTY, self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._up = self._arrow("▴", +1, "Więcej (+ lub kółko myszy)")
        self._down = self._arrow("▾", -1, "Mniej (− lub kółko myszy)")
        self._arrows_visible()

    def _arrow(self, symbol: str, step: int, tooltip: str) -> QToolButton:
        button = QToolButton(self)
        button.setText(symbol)
        button.setToolTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setAutoRepeat(True)
        button.clicked.connect(lambda _checked=False: self.nudge(step))
        return button

    # ------------------------------------------------------------------- state

    @property
    def value(self) -> int | None:
        return self._value

    def set_value(self, value: int | None) -> None:
        """Show a value without announcing it: what the core stored is not a player's edit."""
        self._value = value
        self._label.setText(EMPTY if value is None else str(value))

    @property
    def editable(self) -> bool:
        return self._editable

    def set_editable(self, editable: bool) -> None:
        self._editable = editable
        set_property(self, "state", "open" if editable else "locked")
        self._arrows_visible()

    def _arrows_visible(self) -> None:
        show = self._editable and (self._hovered or self.hasFocus())
        self._up.setVisible(show)
        self._down.setVisible(show)

    # ------------------------------------------------------------------ input

    def nudge(self, step: int) -> None:
        if not self._editable:
            self.locked.emit()
            return
        value = max(0, min(MAX_GOALS, (self._value or 0) + step))
        self._set_by_player(value)

    def _set_by_player(self, value: int) -> None:
        self.set_value(value)
        self.changed.emit(value)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            event.ignore()  # a shortcut of the window, not ours
            return

        key = event.key()
        text = event.text()
        if len(text) == 1 and text.isdigit():
            if not self._editable:
                self.locked.emit()
            else:
                self._set_by_player(int(text))
                self.entered.emit()
            event.accept()
        elif key in NUDGE_KEYS:
            self.nudge(NUDGE_KEYS[key])
            event.accept()
        elif key in ARROW_KEYS and not modifiers & Qt.KeyboardModifier.ShiftModifier:
            self.navigate.emit(*ARROW_KEYS[key])
            event.accept()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta:
            self.nudge(1 if delta > 0 else -1)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    # ----------------------------------------------------------- hover and focus

    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        self._arrows_visible()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._arrows_visible()
        super().leaveEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._arrows_visible()
        self.focus_changed.emit(True)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._arrows_visible()
        self.focus_changed.emit(False)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._label.setGeometry(0, 0, self.width() - ARROW_WIDTH, self.height())
        half = self.height() // 2
        self._up.setGeometry(self.width() - ARROW_WIDTH - 2, 2, ARROW_WIDTH, half - 2)
        self._down.setGeometry(self.width() - ARROW_WIDTH - 2, half, ARROW_WIDTH, half - 2)
