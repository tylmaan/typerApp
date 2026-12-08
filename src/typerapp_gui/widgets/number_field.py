"""A whole number that is typed, nudged with the keys, the wheel or the two buttons beside it.

The rules are the ones of the terminal version's setting row: digits typed in a row build one
number (a deadline of 60 minutes needs two of them), Backspace takes the last one away, and plus
and minus or the left and right arrow change it by one. Every change is announced at once,
because there is no "save" in this application.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QWidget

WIDTH, HEIGHT = 150, 38

#: Keys that nudge the value, with how far. The arrows do it too, as in the terminal version.
STEP_KEYS = {
    Qt.Key.Key_Plus: 1,
    Qt.Key.Key_Equal: 1,
    Qt.Key.Key_Right: 1,
    Qt.Key.Key_Minus: -1,
    Qt.Key.Key_Underscore: -1,
    Qt.Key.Key_Left: -1,
}


class NumberField(QFrame):
    #: The player changed the value: the new number.
    changed = Signal(int)
    #: Up or down was pressed: how far to move, ``-1`` or ``1``.
    navigate = Signal(int)
    #: The cursor came into the field, so a page that scrolls can show it.
    focused = Signal()

    def __init__(self, minimum: int, maximum: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("numberField")
        self.setFixedSize(WIDTH, HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.minimum = minimum
        self.maximum = maximum
        self._value = minimum
        #: Digits typed in a row build one number until something else is done.
        self._typing = False

        self._label = QLabel(str(minimum), self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._less = self._button("−", -1, "Mniej (− lub ←)")
        self._more = self._button("+", 1, "Więcej (+ lub →)")

        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(0)
        row.addWidget(self._less)
        row.addWidget(self._label, 1)
        row.addWidget(self._more)

    def _button(self, symbol: str, step: int, tooltip: str) -> QToolButton:
        button = QToolButton(self)
        button.setText(symbol)
        button.setToolTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setAutoRepeat(True)
        button.setFixedWidth(30)
        button.clicked.connect(lambda _checked=False: self.nudge(step))
        return button

    # ------------------------------------------------------------------- state

    @property
    def value(self) -> int:
        return self._value

    def set_value(self, value: int) -> None:
        """Show a value without announcing it: what the core stored is not a player's edit."""
        self._value = value
        self._label.setText(str(value))
        self._less.setEnabled(value > self.minimum)
        self._more.setEnabled(value < self.maximum)

    def nudge(self, step: int) -> None:
        self._typing = False
        self._commit(self._value + step)

    def _commit(self, candidate: int) -> None:
        value = max(self.minimum, min(self.maximum, candidate))
        if value == self._value:
            return
        self.set_value(value)
        self.changed.emit(value)

    # ------------------------------------------------------------------- input

    def keyPressEvent(self, event: QKeyEvent) -> None:
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            event.ignore()  # a shortcut of the window, not ours
            return

        key = event.key()
        text = event.text()
        if len(text) == 1 and text.isdigit():
            digit = int(text)
            candidate = self._value * 10 + digit if self._typing else digit
            if candidate > self.maximum:
                candidate = digit
            self._typing = True
            self._commit(candidate)
            event.accept()
        elif key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self._commit(self._value // 10)
            event.accept()
        elif key in STEP_KEYS and not modifiers & Qt.KeyboardModifier.ShiftModifier:
            self.nudge(STEP_KEYS[key])
            event.accept()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not modifiers:
            self.navigate.emit(-1 if key == Qt.Key.Key_Up else 1)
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

    def focusInEvent(self, event: QFocusEvent) -> None:
        self._typing = False
        super().focusInEvent(event)
        self.focused.emit()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        self._typing = False
        super().focusOutEvent(event)
