"""One match of a matchday, as a card the player types into.

Every match is a widget of its own, so a saved prediction or a new result redraws one card and
not the list. The row reports what the player did through signals and never talks to the
controller itself: that is the page's job, which keeps the row a plain piece of drawing.
"""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QContextMenuEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from typerapp_core.models import Match, MatchStatus, Prediction
from typerapp_gui.theme import PALETTE, RADIUS, set_property
from typerapp_gui.widgets.elided_label import ElidedLabel
from typerapp_gui.widgets.score_field import ScoreField
from typerapp_text.formatting import format_kickoff, format_status

HOME, AWAY = 0, 1

#: Which colour a status is drawn in. A match that will not be played as planned shares one.
STATE_OF = {
    MatchStatus.SCHEDULED: "scheduled",
    MatchStatus.LIVE: "live",
    MatchStatus.FINISHED: "finished",
    MatchStatus.POSTPONED: "void",
    MatchStatus.CANCELLED: "void",
}

#: How long the points take to count up once a match is settled, and how long a card flashes.
COUNT_MS = 450
FLASH_MS = 700
FLASH_ALPHA = 70


class MatchRow(QFrame):
    #: ``(match_id, home, away)``: both numbers are in, so the score can be saved.
    score_entered = Signal(int, int, int)
    #: ``(match_id)``: the joker button was pressed.
    joker_clicked = Signal(int)
    #: ``(match_id, field, dx, dy)``: an arrow key asks to move to another field or match.
    navigate = Signal(int, int, int, int)
    #: ``(match_id)``: the second digit of a score was typed, so the next match is next.
    advance = Signal(int)
    #: ``(match_id)``: the player tried to type into a match that takes no predictions.
    locked = Signal(int)
    #: ``(match_id, global position)``: the right button was pressed on the card.
    menu_requested = Signal(int, QPoint)
    #: ``(match_id, field)``: the cursor came into one of the card's fields.
    cursor_entered = Signal(int, int)

    def __init__(
        self,
        match: Match,
        prediction: Prediction | None = None,
        *,
        editable: bool = True,
        points: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("matchRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._match = match
        self._editable = editable
        self._joker = False
        self._saved = False
        self._points = points
        self._flash = 0.0
        self._counter: QVariantAnimation | None = None
        self._flasher: QPropertyAnimation | None = None

        self._build()
        if prediction is not None:
            self._take(prediction)
        self._refresh()

    # --------------------------------------------------------------- the layout

    def _build(self) -> None:
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 8, 12, 8)
        row.setSpacing(8)

        self._time = QLabel(self)
        self._time.setProperty("role", "muted")
        self._time.setFixedWidth(106)

        self._home_team = ElidedLabel(self._match.home_team, self)
        self._home_team.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._away_team = ElidedLabel(self._match.away_team, self)
        self._away_team.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.home_field = ScoreField(self)
        self.away_field = ScoreField(self)
        self.home_field.setToolTip("Gole gospodarza")
        self.away_field.setToolTip("Gole gościa")
        colon = QLabel(":", self)
        colon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._status = QLabel(self)
        self._status.setObjectName("statusChip")
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status.setFixedWidth(96)

        self._result = QLabel(self)
        self._result.setObjectName("resultScore")
        self._result.setFixedWidth(44)
        self._result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._points_label = QLabel(self)
        self._points_label.setObjectName("points")
        self._points_label.setFixedWidth(48)

        self._saved_mark = QLabel("✔", self)
        self._saved_mark.setObjectName("savedMark")
        self._saved_mark.setFixedWidth(16)
        self._saved_mark.setToolTip("Typ zapisany")

        self._joker_button = QPushButton(self)
        self._joker_button.setObjectName("jokerButton")
        self._joker_button.setFixedSize(38, 38)
        self._joker_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._joker_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._joker_button.clicked.connect(
            lambda _checked=False: self.joker_clicked.emit(self.match_id)
        )

        # A widget that is hidden would leave the layout and shift everything after it, so these
        # keep their place: every row has its columns where every other row has them.
        for widget in (self._joker_button, self._saved_mark):
            policy = widget.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            widget.setSizePolicy(policy)

        row.addWidget(self._time)
        row.addWidget(self._home_team, 1)
        row.addWidget(self.home_field)
        row.addWidget(colon)
        row.addWidget(self.away_field)
        row.addWidget(self._away_team, 1)
        row.addWidget(self._status)
        row.addWidget(self._result)
        row.addWidget(self._points_label)
        row.addWidget(self._joker_button)
        row.addWidget(self._saved_mark)

        for index, field in enumerate((self.home_field, self.away_field)):
            field.changed.connect(lambda _value, i=index: self._on_changed(i))
            field.entered.connect(lambda i=index: self._after_typing(i))
            field.navigate.connect(
                lambda dx, dy, i=index: self.navigate.emit(self.match_id, i, dx, dy)
            )
            field.locked.connect(lambda: self.locked.emit(self.match_id))
            field.focus_changed.connect(lambda focused, i=index: self._on_focus(i, focused))

    def _on_focus(self, index: int, focused: bool) -> None:
        self._show_focus()
        if focused:
            self.cursor_entered.emit(self.match_id, index)

    # ------------------------------------------------------------------- state

    @property
    def match(self) -> Match:
        return self._match

    @property
    def match_id(self) -> int:
        return self._match.id or 0

    @property
    def editable(self) -> bool:
        return self._editable

    @property
    def home(self) -> int | None:
        return self.home_field.value

    @property
    def away(self) -> int | None:
        return self.away_field.value

    @property
    def joker(self) -> bool:
        return self._joker

    @property
    def saved(self) -> bool:
        return self._saved

    @property
    def points(self) -> int | None:
        return self._points

    @property
    def is_complete(self) -> bool:
        return self.home is not None and self.away is not None

    def field(self, index: int) -> ScoreField:
        return self.home_field if index == HOME else self.away_field

    def focus_field(self, index: int) -> None:
        self.field(index).setFocus(Qt.FocusReason.ShortcutFocusReason)

    def has_focus_inside(self) -> bool:
        return self.home_field.hasFocus() or self.away_field.hasFocus()

    # --------------------------------------------------------- what the core says

    def _take(self, prediction: Prediction) -> None:
        self.home_field.set_value(prediction.home_goals)
        self.away_field.set_value(prediction.away_goals)
        self._joker = prediction.joker
        self._saved = True

    def apply(self, prediction: Prediction) -> None:
        """Take over what the core stored, once the controller confirmed a save."""
        self._take(prediction)
        self._refresh()

    def clear(self) -> None:
        """Empty the card, used when another player takes the seat."""
        self.home_field.set_value(None)
        self.away_field.set_value(None)
        self._joker = False
        self._saved = False
        self._refresh()

    def set_joker(self, joker: bool) -> None:
        self._joker = joker
        self._refresh()

    def update_match(self, match: Match, *, editable: bool) -> None:
        """A result arrived: the same card, with a new status and a new score."""
        self._match = match
        self._editable = editable
        self._refresh()

    # ------------------------------------------------------------- what the player does

    def _on_changed(self, _index: int) -> None:
        if self.is_complete:
            self.score_entered.emit(self.match_id, self.home or 0, self.away or 0)
        else:
            self._saved = False
            self._refresh()

    def _after_typing(self, index: int) -> None:
        """A digit went in: two keystrokes fill a match, so move on to wherever is next."""
        if index == HOME:
            self.focus_field(AWAY)
        elif self.home is None:
            self.focus_field(HOME)
        else:
            self.advance.emit(self.match_id)

    def _show_focus(self) -> None:
        set_property(self, "active", self.has_focus_inside())

    # ------------------------------------------------------------------- drawing

    def _refresh(self) -> None:
        match = self._match
        settled = match.is_settled and match.score is not None

        self._time.setText(format_kickoff(match.kickoff))
        self._status.setText(format_status(match.status))
        set_property(self._status, "state", STATE_OF[match.status])

        self.home_field.set_editable(self._editable)
        self.away_field.set_editable(self._editable)

        self._result.setText(str(match.score) if settled else "")
        if self._counter is None:  # while counting, the animation owns this label
            self._points_label.setText("" if self._points is None else f"+{self._points}")
        self._saved_mark.setVisible(self._saved and not settled)

        playable = self._editable and self.is_complete
        self._joker_button.setText("★" if self._joker else "☆")
        self._joker_button.setEnabled(playable)
        self._joker_button.setVisible(self._editable or self._joker)
        self._joker_button.setToolTip(
            "Joker: punkty za ten mecz ×2 (J)" if playable else "Joker wymaga wytypowanego wyniku"
        )
        set_property(self._joker_button, "joker", self._joker)

    # -------------------------------------------------------------------- points

    def set_points(self, total: int | None) -> None:
        """Show what the prediction was worth, with no animation."""
        self._stop_counting()
        self._points = total
        self._refresh()

    def award(self, total: int) -> None:
        """Count the points up from zero, so they look like they are landing on the card."""
        self.flash()
        self._stop_counting()
        self._points = total
        if total <= 0:
            self._refresh()
            return
        self._counter = QVariantAnimation(self)
        self._counter.setDuration(COUNT_MS)
        self._counter.setStartValue(0)
        self._counter.setEndValue(total)
        self._counter.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._counter.valueChanged.connect(lambda v: self._points_label.setText(f"+{int(v)}"))
        self._counter.finished.connect(self._counting_done)
        self._points_label.setText("+0")
        self._counter.start()

    def _counting_done(self) -> None:
        if self._counter is not None:
            self._counter.deleteLater()
            self._counter = None
        self._refresh()

    def _stop_counting(self) -> None:
        if self._counter is not None:
            self._counter.stop()
            self._counter.deleteLater()
            self._counter = None

    # --------------------------------------------------------------------- flash

    def _get_flash(self) -> float:
        return self._flash

    def _set_flash(self, value: float) -> None:
        self._flash = value
        self.update()

    flash_level = Property(float, _get_flash, _set_flash)

    def flash(self) -> None:
        """Light the card up and let it fade, so a result arriving elsewhere catches the eye."""
        if self._flasher is not None:
            self._flasher.stop()
        self._flasher = QPropertyAnimation(self, b"flash_level", self)
        self._flasher.setDuration(FLASH_MS)
        self._flasher.setStartValue(1.0)
        self._flasher.setEndValue(0.0)
        self._flasher.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._flasher.start()

    def set_outcome_visible(self, visible: bool) -> None:
        """Show or drop the two columns for the result and the points.

        While nothing of a matchday has been played they would only be empty, so the page drops
        them from every card at once, and the names get the room.
        """
        self._result.setVisible(visible)
        self._points_label.setVisible(visible)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.menu_requested.emit(self.match_id, event.globalPos())
        event.accept()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self._flash <= 0.0:
            return
        colour = QColor(PALETTE.accent)
        colour.setAlpha(int(FLASH_ALPHA * self._flash))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), RADIUS, RADIUS)
