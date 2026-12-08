"""One matchday in a player's profile: what it was worth and how much of it has been played."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from typerapp_core.ranking import MatchdayPoints
from typerapp_gui.theme import SPACING
from typerapp_text.formatting import plural_predictions

LINE_HEIGHT = 46


class ProfileLine(QFrame):
    #: The player asked to see this matchday: its id.
    activated = Signal(int)
    #: The cursor came onto the line: the matchday id, so a page that scrolls can show it.
    focused = Signal(int)
    #: An up or down arrow was pressed: the matchday id and how far to move.
    navigate = Signal(int, int)

    def __init__(self, row: MatchdayPoints, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("profileLine")
        self.setFixedHeight(LINE_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Enter lub dwuklik: typy z tej kolejki")
        self.matchday_id: int = row.matchday.id  # type: ignore[assignment]

        self._number = QLabel(self)
        self._number.setObjectName("lineNumber")
        self._number.setMinimumWidth(110)
        self._points = QLabel(self)
        self._points.setObjectName("linePoints")
        self._points.setFixedWidth(84)
        self._points.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._state = QLabel(self)
        self._state.setProperty("role", "muted")

        line = QHBoxLayout(self)
        line.setContentsMargins(SPACING * 2, 0, SPACING * 2, 0)
        line.setSpacing(SPACING * 2)
        line.addWidget(self._number)
        line.addWidget(self._points)
        line.addWidget(self._state, 1)
        self.update_row(row)

    @property
    def points_text(self) -> str:
        return self._points.text()

    @property
    def state_text(self) -> str:
        return self._state.text()

    def update_row(self, row: MatchdayPoints) -> None:
        self.row = row
        self._number.setText(f"Kolejka {row.matchday.number}")
        self._points.setText(f"{row.points} pkt" if row.predictions else "—")
        state = plural_predictions(row.predictions) if row.predictions else "bez typów"
        if not row.is_finished:
            state += f" · rozegrano {row.settled} z {row.matches}"
        self._state.setText(state)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not modifiers:
            self.activated.emit(self.matchday_id)
            event.accept()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not modifiers:
            self.navigate.emit(self.matchday_id, -1 if key == Qt.Key.Key_Up else 1)
            event.accept()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.focused.emit(self.matchday_id)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.activated.emit(self.matchday_id)
        event.accept()
