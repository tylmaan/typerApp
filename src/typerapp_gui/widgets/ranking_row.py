"""One player on the leaderboard, as a card that lives as long as the game does.

Every player keeps the same widget while the table changes, so a new result moves the card
instead of redrawing the table: the board slides it to its new place and the card counts its
points up to the new total. The card also remembers how many places it gained or lost since the
player last looked, and says so with an arrow.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from typerapp_core.models import RankingEntry
from typerapp_gui.theme import SPACING, set_property

ROW_HEIGHT = 56

#: How long the points take to count up to a new total, in milliseconds.
COUNT_MS = 600

#: Arrow keys move between cards and between tables, as ``(dx, dy)``.
ARROW_KEYS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}


class RankingRow(QFrame):
    #: The player asked for this player's profile: the player id.
    activated = Signal(int)
    #: The cursor came onto the card: the player id, so a page that scrolls can show it.
    focused = Signal(int)
    #: An arrow key was pressed on the card: the player id and how far to move, ``(dx, dy)``.
    navigate = Signal(int, int, int)

    def __init__(
        self, entry: RankingEntry, *, is_me: bool = False, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("rankingRow")
        self.setFixedHeight(ROW_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Enter lub dwuklik: profil gracza")
        self.player_id = entry.player_id
        self.entry = entry
        self.delta = 0
        self._counter: QVariantAnimation | None = None

        self._position = QLabel(self)
        self._position.setObjectName("rankPosition")
        self._position.setFixedWidth(36)
        self._position.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._name = QLabel(self)
        self._name.setObjectName("rankName")
        self._you = QLabel("ty", self)
        self._you.setObjectName("rankYou")
        self._details = QLabel(self)
        self._details.setProperty("role", "muted")
        self._movement = QLabel(self)
        self._movement.setObjectName("rankMove")
        self._movement.setFixedWidth(44)
        self._movement.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._points = QLabel(self)
        self._points.setObjectName("rankPoints")
        self._points.setFixedWidth(84)
        self._points.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        row = QHBoxLayout(self)
        row.setContentsMargins(SPACING, 0, SPACING * 2, 0)
        row.setSpacing(SPACING)
        row.addWidget(self._position)
        row.addWidget(self._name)
        row.addWidget(self._you, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        row.addWidget(self._details)
        row.addWidget(self._movement)
        row.addWidget(self._points)

        self.set_me(is_me)
        self._show(entry, 0)
        self._points.setText(f"{entry.points} pkt")

    # ----------------------------------------------------------------- content

    @property
    def is_me(self) -> bool:
        return bool(self.property("me"))

    @property
    def counting(self) -> bool:
        return self._counter is not None

    @property
    def points_text(self) -> str:
        return self._points.text()

    @property
    def movement_text(self) -> str:
        return self._movement.text()

    def set_me(self, is_me: bool) -> None:
        """The player holding the keyboard is marked, with a word as well as with a colour."""
        set_property(self, "me", is_me)
        self._you.setVisible(is_me)

    def update_entry(self, entry: RankingEntry, delta: int = 0, *, animate: bool = False) -> None:
        """New numbers for the same player. ``delta`` is how many places they gained."""
        previous = self.entry
        self._show(entry, delta)
        self._stop_counting()
        if animate and entry.points != previous.points:
            self._count(previous.points, entry.points)
        else:
            self._points.setText(f"{entry.points} pkt")

    def _show(self, entry: RankingEntry, delta: int) -> None:
        self.entry = entry
        self.delta = delta
        self._position.setText(f"{entry.position}.")
        set_property(self._position, "leader", entry.position == 1)
        self._name.setText(entry.player_name)
        self._details.setText(
            f"dokładne {entry.exact_hits} · różnice {entry.difference_hits}"
            f" · rozstrzygnięcia {entry.outcome_hits}"
        )
        if delta > 0:
            self._movement.setText(f"▲{delta}")
            set_property(self._movement, "state", "up")
        elif delta < 0:
            self._movement.setText(f"▼{-delta}")
            set_property(self._movement, "state", "down")
        else:
            self._movement.setText("—")
            set_property(self._movement, "state", "same")

    # ------------------------------------------------------------------ counting

    def _count(self, start: int, end: int) -> None:
        self._counter = QVariantAnimation(self)
        self._counter.setDuration(COUNT_MS)
        self._counter.setStartValue(start)
        self._counter.setEndValue(end)
        self._counter.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._counter.valueChanged.connect(lambda v: self._points.setText(f"{int(v)} pkt"))
        self._counter.finished.connect(self._counting_done)
        self._counter.start()

    def _counting_done(self) -> None:
        if self._counter is not None:
            self._counter.deleteLater()
            self._counter = None
        self._points.setText(f"{self.entry.points} pkt")

    def _stop_counting(self) -> None:
        if self._counter is not None:
            self._counter.stop()
            self._counter.deleteLater()
            self._counter = None

    # --------------------------------------------------------------------- input

    def keyPressEvent(self, event: QKeyEvent) -> None:
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not modifiers:
            self.activated.emit(self.player_id)
            event.accept()
        elif key in ARROW_KEYS and not modifiers:
            self.navigate.emit(self.player_id, *ARROW_KEYS[key])
            event.accept()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.focused.emit(self.player_id)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.activated.emit(self.player_id)
        event.accept()
