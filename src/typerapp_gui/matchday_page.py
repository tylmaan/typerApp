"""The matchday page: the matches of one round, and the predictions typed into them.

The page owns every call into the controller. The rows only report what the player did, and the
core answers through events, which come back here and update exactly the rows they concern. The
same arrangement as the terminal version, only drawn with cards instead of lines.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import timedelta

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from typerapp_core.controller import TyperController
from typerapp_core.events import (
    ActivePlayerChanged,
    DemoModeChanged,
    MatchesUpdated,
    PointsAwarded,
    PredictionSaved,
    ResultsUpdated,
    SettingsChanged,
)
from typerapp_core.models import Matchday, MatchStatus
from typerapp_core.repository import ACTIVE_LEAGUE
from typerapp_core.scoring import PredictionError
from typerapp_core.session import Session
from typerapp_gui.bridge import EventBridge
from typerapp_gui.dialogs import ResultDialog
from typerapp_gui.scrolling import reveal
from typerapp_gui.theme import SPACING, set_property
from typerapp_gui.transitions import pulse, stop_pulse
from typerapp_gui.widgets.match_row import AWAY, HOME, MatchRow
from typerapp_text.formatting import format_countdown, format_joker, plural_matches
from typerapp_text.messages import explain_prediction_error

#: When the countdown starts to look worried, and when it starts to breathe.
SOON = timedelta(hours=1)
URGENT = timedelta(minutes=5)

#: Milliseconds between two simulated matches, long enough to watch the points land.
SIMULATION_MS = 1000

#: Seconds before the "you cannot type here" notice may appear again, so a held key does not
#: stack one notice per repeat.
LOCKED_NOTICE_GAP = 2.0

NAVIGATION = "⇧←→ lub [ ] kolejka · ↑↓ mecz · ←→ pole"


class MatchdayPage(QWidget):
    def __init__(
        self,
        session: Session,
        bridge: EventBridge,
        notify: Callable[[str], None],
        sync: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.session = session
        self._notify = notify
        self._sync = sync or (lambda: None)
        self._dialog: QDialog | None = None
        self._menu: QMenu | None = None
        self._cursor: tuple[int, int] | None = None  # the card and field the cursor was last on
        self._matchday_id: int | None = None
        self._viewed_player_id: int | None = None
        self._matchdays: list[Matchday] = []
        self._rows: dict[int, MatchRow] = {}
        self._order: list[int] = []
        self._pending_award: tuple[int, int] | None = None
        self._simulating: list[int] = []
        self._simulation_timer: QTimer | None = None
        self._last_locked_notice = 0.0
        self._was_open: bool | None = None

        self._build()
        self._add_actions()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh_countdown)
        self._cancels = [
            bridge.subscribe(PredictionSaved, self._on_prediction_saved),
            bridge.subscribe(ActivePlayerChanged, lambda _: self._reload_predictions()),
            bridge.subscribe(ResultsUpdated, self._on_results),
            bridge.subscribe(PointsAwarded, self._on_points_awarded),
            bridge.subscribe(MatchesUpdated, self._on_matches_updated),
            bridge.subscribe(SettingsChanged, self._on_settings_changed),
            bridge.subscribe(DemoModeChanged, lambda _: self.reset()),
        ]
        self.reset()

    # ----------------------------------------------------------------- access

    @property
    def controller(self) -> TyperController:
        return self.session.controller

    @property
    def matchday_id(self) -> int | None:
        return self._matchday_id

    @property
    def player_id(self) -> int | None:
        if self._viewed_player_id is not None:
            return self._viewed_player_id
        player = self.controller.active_player()
        return player.id if player else None

    @property
    def is_own(self) -> bool:
        """Only the player holding the keyboard may type; another card is read-only."""
        active = self.controller.active_player()
        return self._viewed_player_id is None or (
            active is not None and active.id == self._viewed_player_id
        )

    @property
    def rows(self) -> list[MatchRow]:
        return [self._rows[match_id] for match_id in self._order]

    @property
    def simulating(self) -> bool:
        return bool(self._simulating)

    def shutdown(self) -> None:
        """Stop listening and stop the clocks, for when the window closes."""
        for cancel in self._cancels:
            cancel()
        self._cancels = []
        self._timer.stop()
        self._stop_simulation()

    # ----------------------------------------------------------------- layout

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACING * 2, SPACING * 2, SPACING * 2, SPACING)
        outer.setSpacing(SPACING)

        top = QHBoxLayout()
        top.setSpacing(SPACING)
        self._title = QLabel(self)
        self._title.setProperty("role", "title")
        self._previous = self._arrow("◀", "Poprzednia kolejka ([ lub ⇧←)", -1)
        self._position = QLabel(self)
        self._position.setProperty("role", "muted")
        self._position.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._position.setMinimumWidth(48)
        self._next = self._arrow("▶", "Następna kolejka (] lub ⇧→)", 1)
        self._countdown = QLabel(self)
        self._countdown.setObjectName("countdown")
        top.addWidget(self._title)
        top.addWidget(self._previous)
        top.addWidget(self._position)
        top.addWidget(self._next)
        top.addStretch(1)
        top.addWidget(self._countdown)
        outer.addLayout(top)

        self._whose = QLabel(self)
        self._whose.setProperty("role", "muted")
        outer.addWidget(self._whose)

        self._empty = QLabel(
            "Brak kolejek do wyświetlenia.\nWłącz tryb demo albo wybierz ligę i pobierz wyniki.",
            self,
        )
        self._empty.setProperty("role", "muted")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self._empty, 1)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list = QWidget()
        self._column = QVBoxLayout(self._list)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(8)
        self._column.addStretch(1)
        self._scroll.setWidget(self._list)
        outer.addWidget(self._scroll, 1)

        bottom = QHBoxLayout()
        self._summary = QLabel(self)
        self._summary.setProperty("role", "muted")
        self._simulate_button = QPushButton("Rozegraj kolejkę", self)
        self._simulate_button.setProperty("role", "secondary")
        self._simulate_button.setToolTip("Tryb demo: rozgrywa mecze po kolei (R)")
        self._simulate_button.clicked.connect(lambda _checked=False: self.simulate())
        self._result_button = QPushButton("Wpisz wynik", self)
        self._result_button.setProperty("role", "secondary")
        self._result_button.setToolTip("Wpisz prawdziwy wynik wybranego meczu (W)")
        # Pressing it must not take the cursor off the card whose result is wanted.
        self._result_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._result_button.clicked.connect(lambda _checked=False: self.enter_result_for_focused())
        bottom.addWidget(self._summary, 1)
        bottom.addWidget(self._result_button)
        bottom.addWidget(self._simulate_button)
        outer.addLayout(bottom)

        self._hints = QLabel(self)
        self._hints.setProperty("role", "muted")
        outer.addWidget(self._hints)

    def _arrow(self, symbol: str, tooltip: str, step: int) -> QToolButton:
        button = QToolButton(self)
        button.setText(symbol)
        button.setToolTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(lambda _checked=False: self.switch_matchday(step))
        return button

    def _add_actions(self) -> None:
        """Keys that belong to this page only, so they work wherever focus is inside it."""
        self._actions = {
            "joker": self._action("J", self.toggle_joker_on_focused),
            "previous": self._action(["[", "Shift+Left"], lambda: self.switch_matchday(-1)),
            "next": self._action(["]", "Shift+Right"], lambda: self.switch_matchday(1)),
            "simulate": self._action("R", self.simulate),
            "result": self._action("W", self.enter_result_for_focused),
            "sync": self._action("S", self._sync),
        }

    def _action(self, keys: str | list[str], callback: Callable[[], object]) -> QAction:
        action = QAction(self)
        shortcuts = [QKeySequence(key) for key in ([keys] if isinstance(keys, str) else keys)]
        action.setShortcuts(shortcuts)
        action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        action.triggered.connect(lambda _checked=False: callback())
        self.addAction(action)
        return action

    # ------------------------------------------------------------ choosing a matchday

    def reset(self) -> None:
        """Open the matchday there is still something to do in, for the game that is active."""
        self._stop_simulation()
        matchday = self.controller.current_matchday()
        self.show_matchday(matchday.id if matchday else None)

    def show_matchday(self, matchday_id: int | None, player_id: int | None = None) -> None:
        self._matchday_id = matchday_id
        self._viewed_player_id = player_id
        self._matchdays = self.controller.matchdays()
        self._rebuild()

    def switch_matchday(self, step: int) -> None:
        """Walk through the matchdays of the league without going back to a menu."""
        if len(self._matchdays) < 2:
            self._notify("To jedyna kolejka w tej lidze")
            return
        ids = [day.id for day in self._matchdays]
        current = ids.index(self._matchday_id) if self._matchday_id in ids else 0
        self._stop_simulation()
        self._matchday_id = ids[(current + step) % len(ids)]
        self._rebuild()

    # ------------------------------------------------------------------ the rows

    def _editable(self, is_open: bool, status: MatchStatus) -> bool:
        return is_open and self.is_own and status is MatchStatus.SCHEDULED

    def _clear_rows(self) -> None:
        for row in self._rows.values():
            self._column.removeWidget(row)
            row.hide()
            row.deleteLater()
        self._rows = {}
        self._order = []

    def _focus_is_inside(self) -> bool:
        focus = QApplication.focusWidget()
        return focus is not None and self.isAncestorOf(focus)

    def _rebuild(self) -> None:
        """New matches, another matchday, another game: build the cards again."""
        # The field that has the keyboard is about to be thrown away; remember it had it.
        had_focus = self._focus_is_inside()
        self._clear_rows()
        controller = self.controller
        matchday_id = self._matchday_id
        if matchday_id is None or controller.matchday(matchday_id) is None:
            self._matchday_id = None
            self._refresh_chrome()
            return

        is_open = controller.is_open(matchday_id)
        predictions = controller.predictions(matchday_id, self.player_id)
        for match in controller.matches(matchday_id):
            prediction = predictions.get(match.id)
            breakdown = controller.points_for(prediction, match) if prediction else None
            row = MatchRow(
                match,
                prediction,
                editable=self._editable(is_open, match.status),
                points=breakdown.total if breakdown else None,
            )
            self._wire(row)
            self._column.insertWidget(self._column.count() - 1, row)
            self._rows[row.match_id] = row
            self._order.append(row.match_id)

        self._refresh_outcome()
        self._refresh_chrome()
        self._award_points()
        if self.isVisible() and (had_focus or QApplication.focusWidget() is None):
            self.focus_first_gap()

    def _refresh_outcome(self) -> None:
        """The result and points columns exist once something of the matchday has been played."""
        wanted = any(row.match.status is not MatchStatus.SCHEDULED for row in self._rows.values())
        for row in self._rows.values():
            row.set_outcome_visible(wanted)

    @property
    def outcome_visible(self) -> bool:
        return any(not row._result.isHidden() for row in self._rows.values())

    def _wire(self, row: MatchRow) -> None:
        row.score_entered.connect(self._save)
        row.joker_clicked.connect(self._toggle_joker)
        row.navigate.connect(self._navigate)
        row.advance.connect(self._advance)
        row.locked.connect(self._on_locked)
        row.menu_requested.connect(self._show_menu)
        row.cursor_entered.connect(self._remember_cursor)

    def focus_first_gap(self) -> None:
        """Put the cursor where the player would type next.

        In a matchday that takes no predictions there is no such place, and the cursor still has
        to stay on the page: the keys that walk to another matchday only work while it does, so
        it goes to the first card, locked as it is.
        """
        rows = self.rows
        editable = [row for row in rows if row.editable]
        if editable:
            target = next((row for row in editable if not row.is_complete), editable[0])
        else:
            target = rows[0] if rows else None
        if target is not None:
            target.focus_field(HOME if target.home is None else AWAY)
        else:
            self.setFocus()  # an empty page still holds the keyboard

    def focused_row(self) -> MatchRow | None:
        return next((row for row in self.rows if row.has_focus_inside()), None)

    # ---------------------------------------------------------- what the player does

    def _save(self, match_id: int, home: int, away: int) -> None:
        try:
            self.controller.save_prediction(match_id, home, away)
        except PredictionError as error:
            self._notify(explain_prediction_error(error))
            self._reload_predictions()

    def _toggle_joker(self, match_id: int) -> None:
        try:
            self.controller.toggle_joker(match_id)
        except PredictionError as error:
            self._notify(explain_prediction_error(error))

    def toggle_joker_on_focused(self) -> None:
        row = self.focused_row()
        if row is None:
            self._notify("Wybierz mecz, na którym ma być joker")
        elif not row.is_complete:
            self._notify("Najpierw wytypuj wynik tego meczu")
        else:
            self._toggle_joker(row.match_id)

    # ------------------------------------------------------------------ the result

    def enter_result_for_focused(self) -> None:
        """Type in the real result of the match under the cursor, which needs no source."""
        row = self.focused_row()
        if row is None and QApplication.focusWidget() is self and self._cursor is not None:
            # A click on the button gave the focus to the page; the card it left is the one meant.
            row = self._rows.get(self._cursor[0])
            if row is not None:
                row.focus_field(self._cursor[1])
        if row is None:
            self._notify("Wybierz mecz, którego wynik chcesz wpisać")
            return
        self.ask_result(row.match_id)

    def ask_result(self, match_id: int) -> None:
        matchday_id = self._matchday_id
        match = self.controller.match(match_id)
        if match is None or matchday_id is None or self.controller.is_finished(matchday_id):
            return
        if self._dialog is not None:
            self._dialog.reject()
        dialog = ResultDialog(match, self.window())
        self._dialog = dialog

        def done(result: int) -> None:
            self._dialog = None
            score = dialog.score
            if result == QDialog.DialogCode.Accepted and score is not None:
                self.controller.enter_result(match_id, score)
                self._notify(f"Zapisano wynik {score}")
            dialog.deleteLater()

        dialog.finished.connect(done)
        dialog.open()

    @property
    def dialog(self) -> QDialog | None:
        return self._dialog

    @property
    def menu(self) -> QMenu | None:
        return self._menu

    def _remember_cursor(self, match_id: int, field: int) -> None:
        self._cursor = (match_id, field)
        row = self._rows.get(match_id)
        if row is not None:
            reveal(self._scroll, row)  # the page follows the cursor

    def _show_menu(self, match_id: int, position: QPoint) -> None:
        """The right button on a card: the things that can be done with that match."""
        row = self._rows.get(match_id)
        matchday_id = self._matchday_id
        if row is None or matchday_id is None:
            return
        controller = self.controller
        menu = QMenu(self)
        result = menu.addAction("Wpisz wynik…	W")
        result.setEnabled(not controller.is_finished(matchday_id))
        result.triggered.connect(lambda _checked=False: self.ask_result(match_id))
        joker = menu.addAction("Zdejmij jokera	J" if row.joker else "Postaw jokera	J")
        joker.setEnabled(controller.is_open(matchday_id) and self.is_own and row.is_complete)
        joker.triggered.connect(lambda _checked=False: self._toggle_joker(match_id))
        self._menu = menu
        menu.popup(position)

    def _navigate(self, match_id: int, field: int, dx: int, dy: int) -> None:
        index = self._order.index(match_id)
        if dx:
            self._rows[match_id].focus_field(max(HOME, min(AWAY, field + dx)))
        if dy:
            target = max(0, min(len(self._order) - 1, index + dy))
            self._rows[self._order[target]].focus_field(field)

    def _advance(self, match_id: int) -> None:
        """Two keystrokes fill a match, so the next one that takes predictions is next."""
        index = self._order.index(match_id)
        for following in self._order[index + 1 :]:
            if self._rows[following].editable:
                self._rows[following].focus_field(HOME)
                return

    def _on_locked(self, _match_id: int) -> None:
        """Someone typed into a match that takes no predictions: say why nothing happened."""
        now = time.monotonic()
        if now - self._last_locked_notice < LOCKED_NOTICE_GAP:
            return
        self._last_locked_notice = now

        controller = self.controller
        matchday_id = self._matchday_id
        if not self.is_own:
            text = "To są typy innego gracza, tylko do podglądu"
        elif matchday_id is not None and controller.is_finished(matchday_id):
            text = "Ta kolejka jest zakończona, typy są tylko do podglądu"
        elif matchday_id is not None and not controller.is_open(matchday_id):
            text = "Typowanie tej kolejki jest już zamknięte"
        else:
            text = "Ten mecz już się rozpoczął, nie można go typować"
        self._notify(text)

    # -------------------------------------------------------------- core events

    def _reload_predictions(self) -> None:
        """Another player took the seat, or a result arrived: refill the cards in place."""
        if self._matchday_id is None:
            return
        predictions = self.controller.predictions(self._matchday_id, self.player_id)
        for match_id, row in self._rows.items():
            prediction = predictions.get(match_id)
            row.clear() if prediction is None else row.apply(prediction)
        self._refresh_chrome()

    def _on_prediction_saved(self, event: PredictionSaved) -> None:
        saved = event.prediction
        if saved.player_id != self.player_id or saved.match_id not in self._rows:
            return
        for match_id, row in self._rows.items():
            if match_id == saved.match_id:
                row.apply(saved)
            elif saved.joker and row.joker:
                row.set_joker(False)  # only one joker per matchday
        self._refresh_summary()
        self._update_actions()

    def _on_results(self, event: ResultsUpdated) -> None:
        """Results changed on matches already on screen: same cards, new content."""
        if self._matchday_id is None:
            return
        is_open = self.controller.is_open(self._matchday_id)
        touched = False
        for match_id in event.match_ids:
            row = self._rows.get(match_id)
            match = self.controller.match(match_id) if row else None
            if row is None or match is None:
                continue
            row.update_match(match, editable=self._editable(is_open, match.status))
            row.flash()
            touched = True
        if touched:
            self._refresh_outcome()
            self._refresh_chrome()

    def _on_points_awarded(self, event: PointsAwarded) -> None:
        """Remember what the player scored, and let the card count it up."""
        total = dict(event.points).get(self.player_id) if self.player_id is not None else None
        if total is None:
            return
        self._pending_award = (event.match_id, total)
        self._award_points()

    def _award_points(self) -> None:
        if self._pending_award is None:
            return
        match_id, total = self._pending_award
        row = self._rows.get(match_id)
        if row is not None:
            self._pending_award = None
            row.award(total)

    def _on_matches_updated(self, event: MatchesUpdated) -> None:
        if event.matchday_id == self._matchday_id:
            self._matchdays = self.controller.matchdays()
            self._rebuild()

    def _on_settings_changed(self, event: SettingsChanged) -> None:
        if event.key == ACTIVE_LEAGUE:
            self.reset()  # another league has other matchdays
        else:
            self._refresh_points()  # other rules are worth other points

    def _refresh_points(self) -> None:
        """The rules changed, so every settled card is worth something else now."""
        predictions = (
            self.controller.predictions(self._matchday_id, self.player_id)
            if (self._matchday_id is not None)
            else {}
        )
        for match_id, row in self._rows.items():
            prediction = predictions.get(match_id)
            breakdown = self.controller.points_for(prediction, row.match) if prediction else None
            row.set_points(breakdown.total if breakdown else None)

    # ------------------------------------------------------------ demo simulation

    def simulate(self) -> None:
        """Demo only: play the matchday out one match at a time, like real results coming in."""
        if not self.session.demo or self._simulating or self._matchday_id is None:
            return
        pending = [
            match.id
            for match in self.controller.matches(self._matchday_id)
            if match.status is MatchStatus.SCHEDULED and match.id is not None
        ]
        if not pending:
            self._notify("Wszystkie mecze tej kolejki są już rozegrane")
            return
        self._simulating = pending
        # No tick count here: a timer told to fire N times can lose one when the event loop is
        # busy and leave a match unplayed. It stops itself when the list of matches runs out.
        self._simulation_timer = QTimer(self)
        self._simulation_timer.setInterval(SIMULATION_MS)
        self._simulation_timer.timeout.connect(self._simulation_step)
        self._simulation_timer.start()
        self._update_actions()

    def _simulation_step(self) -> None:
        if self._simulating and self.session.demo:
            self.session.simulate_result(self._simulating.pop(0))
        if self._simulating and self.session.demo:
            return
        self._stop_simulation()
        self._notify("Kolejka rozegrana, sprawdź ranking")
        self._update_actions()

    def _stop_simulation(self) -> None:
        self._simulating = []
        if self._simulation_timer is not None:
            self._simulation_timer.stop()
            self._simulation_timer.deleteLater()
            self._simulation_timer = None

    # --------------------------------------------------------------- the surroundings

    def _refresh_chrome(self) -> None:
        self._refresh_title()
        self._refresh_countdown()
        self._refresh_summary()
        self._update_actions()

    def _refresh_title(self) -> None:
        controller = self.controller
        matchday = controller.matchday(self._matchday_id) if self._matchday_id else None
        has_matchday = matchday is not None
        self._empty.setVisible(not has_matchday)
        self._scroll.setVisible(has_matchday)
        self._countdown.setVisible(has_matchday)
        self._summary.setVisible(has_matchday)

        if matchday is None:
            self._title.setText("Kolejka")
            self._position.setText("")
            self._whose.setText("")
            return

        numbers = [day.id for day in self._matchdays]
        where = numbers.index(matchday.id) + 1 if matchday.id in numbers else 1
        self._title.setText(f"Kolejka {matchday.number}")
        self._position.setText(f"{where}/{max(len(numbers), 1)}")

        player_id = self.player_id
        player = controller.player(player_id) if player_id is not None else None
        name = player.name if player else "brak gracza"
        self._whose.setText(
            f"Typy: {name}" if self.is_own else f"Typy gracza {name}, tylko do podglądu"
        )

    def _refresh_countdown(self) -> None:
        """Runs every second: the closer the deadline, the louder the line gets."""
        controller = self.controller
        matchday_id = self._matchday_id
        if matchday_id is None:
            return
        left = controller.time_left(matchday_id)
        is_open = controller.is_open(matchday_id)

        if not is_open or left is None:
            state = "closed"
            self._countdown.setText("Typowanie zamknięte")
        else:
            state = "urgent" if left <= URGENT else "soon" if left <= SOON else "open"
            self._countdown.setText(f"Zamknięcie typowania za {format_countdown(left)}")

        set_property(self._countdown, "state", state)
        if state == "urgent":
            pulse(self._countdown)
        else:
            stop_pulse(self._countdown)

        # The deadline passing takes the joker away, so the keys and the hint have to follow.
        if is_open != self._was_open:
            self._was_open = is_open
            self._update_actions()

    def _refresh_summary(self) -> None:
        rows = self.rows
        if not rows:
            self._summary.setText("Brak meczów w tej kolejce")
            return
        filled = sum(1 for row in rows if row.saved)
        text = f"Wytypowano {filled} z {plural_matches(len(rows))}"
        joker = next((row for row in rows if row.joker), None)
        if joker is not None:
            text += f" · {format_joker(joker.match)}"
        self._summary.setText(text)

    def _update_actions(self) -> None:
        """Offer only what works in the matchday on screen, and say so in the hint line."""
        matchday_id = self._matchday_id
        controller = self.controller
        has_matchday = matchday_id is not None
        finished = has_matchday and controller.is_finished(matchday_id)
        is_open = has_matchday and controller.is_open(matchday_id)

        self._actions["joker"].setEnabled(is_open and self.is_own)
        self._actions["result"].setEnabled(has_matchday and not finished)
        self._result_button.setVisible(has_matchday)
        self._result_button.setEnabled(has_matchday and not finished)
        self._actions["sync"].setEnabled(not self.session.demo)
        several = len(self._matchdays) > 1
        for key in ("previous", "next"):
            self._actions[key].setEnabled(several)
        self._previous.setEnabled(several)
        self._next.setEnabled(several)

        can_simulate = self.session.demo and has_matchday and not finished and not self._simulating
        self._actions["simulate"].setEnabled(can_simulate)
        self._simulate_button.setVisible(self.session.demo and has_matchday and not finished)
        self._simulate_button.setEnabled(can_simulate)

        if not self.is_own:
            tail = "typy innego gracza, tylko do podglądu"
        elif finished:
            tail = "kolejka zakończona, typy tylko do podglądu"
        elif is_open:
            tail = "0-9 wynik · +/− lub kółko zmienia · J joker"
        else:
            tail = "typowanie zamknięte"
        extra = "" if finished else " · W wynik"
        if not self.session.demo:
            extra += " · S pobierz wyniki"
        self._hints.setText(f"{NAVIGATION} · {tail}{extra}")

    # ---------------------------------------------------------------- visibility

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().showEvent(event)
        self._timer.start()
        self._refresh_countdown()
        if self.focused_row() is None:
            self.focus_first_gap()

    def hideEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().hideEvent(event)
        self._timer.stop()
