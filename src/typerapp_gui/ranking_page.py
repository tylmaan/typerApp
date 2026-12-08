"""The ranking page: the overall table, and the table of every single matchday.

The page asks the controller for a table and hands it to the board, which already holds one card
per player. Only the cards whose numbers changed are touched, and the ones whose place changed
slide there. The arrows (▲▼) mean "since you last looked": while the page is out of sight the
baseline stays where it was, so results that came in elsewhere show up as movement the next time
the page is opened.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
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
    RankingChanged,
    SettingsChanged,
)
from typerapp_core.models import Matchday, RankingEntry
from typerapp_core.repository import ACTIVE_LEAGUE
from typerapp_core.session import Session
from typerapp_gui.bridge import EventBridge
from typerapp_gui.scrolling import reveal
from typerapp_gui.theme import SPACING
from typerapp_gui.widgets.ranking_board import RankingBoard
from typerapp_gui.widgets.ranking_row import RankingRow

#: Milliseconds between the page appearing and the cards starting to slide, so the eye is there.
SLIDE_DELAY_MS = 150

HINTS = "←→ lub [ ] ogólny i kolejki · ↑↓ gracz · Enter lub dwuklik: profil"


def _positions(entries: tuple[RankingEntry, ...]) -> dict[int, int]:
    return {entry.player_id: entry.position for entry in entries}


class RankingPage(QWidget):
    def __init__(
        self,
        session: Session,
        bridge: EventBridge,
        open_profile: Callable[[int], None],
        notify: Callable[[str], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.session = session
        self._open_profile = open_profile
        self._notify = notify
        self._scopes: list[Matchday | None] = [None]
        self._scope = 0
        #: The positions the player last saw, per table: what ▲▼ are counted from.
        self._baseline: dict[int | None, dict[int, int]] = {}

        self._build()
        self._add_actions()
        self._cancels = [
            bridge.subscribe(RankingChanged, lambda _: self._apply()),
            bridge.subscribe(ActivePlayerChanged, lambda _: self._mark_me()),
            bridge.subscribe(MatchesUpdated, lambda _: self._refresh_scopes()),
            bridge.subscribe(SettingsChanged, self._on_settings_changed),
            bridge.subscribe(DemoModeChanged, lambda _: self.reset()),
        ]
        self.reset()

    # ----------------------------------------------------------------- access

    @property
    def controller(self) -> TyperController:
        return self.session.controller

    @property
    def scope_id(self) -> int | None:
        """The matchday whose table is shown, or ``None`` for the overall one."""
        scope = self._scopes[self._scope]
        return scope.id if scope else None

    @property
    def board(self) -> RankingBoard:
        return self._board

    @property
    def rows(self) -> list[RankingRow]:
        return [self._board.row_at(index) for index in range(len(self._board.order))]

    def focused_row(self) -> RankingRow | None:
        return next((row for row in self.rows if row.hasFocus()), None)

    def shutdown(self) -> None:
        for cancel in self._cancels:
            cancel()
        self._cancels = []

    # ----------------------------------------------------------------- layout

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACING * 2, SPACING * 2, SPACING * 2, SPACING)
        outer.setSpacing(SPACING)

        top = QHBoxLayout()
        top.setSpacing(SPACING)
        self._title = QLabel(self)
        self._title.setProperty("role", "title")
        self._previous = self._arrow("◀", "Poprzednia tabela ([ lub ←)", -1)
        self._position = QLabel(self)
        self._position.setProperty("role", "muted")
        self._position.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._position.setMinimumWidth(48)
        self._next = self._arrow("▶", "Następna tabela (] lub →)", 1)
        top.addWidget(self._title)
        top.addWidget(self._previous)
        top.addWidget(self._position)
        top.addWidget(self._next)
        top.addStretch(1)
        outer.addLayout(top)

        self._subtitle = QLabel(self)
        self._subtitle.setProperty("role", "muted")
        outer.addWidget(self._subtitle)

        self._empty = QLabel("Nie ma jeszcze graczy.\nDodaj ich w Ustawieniach.", self)
        self._empty.setProperty("role", "muted")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self._empty, 1)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        self._board = RankingBoard(holder)
        column.addWidget(self._board)
        column.addStretch(1)
        self._scroll.setWidget(holder)
        outer.addWidget(self._scroll, 1)

        hints = QLabel(HINTS, self)
        hints.setProperty("role", "muted")
        outer.addWidget(hints)

    def _arrow(self, symbol: str, tooltip: str, step: int) -> QToolButton:
        button = QToolButton(self)
        button.setText(symbol)
        button.setToolTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(lambda _checked=False: self.switch_scope(step))
        return button

    def _add_actions(self) -> None:
        self._actions = {
            "previous": self._action(["[", "Shift+Left"], lambda: self.switch_scope(-1)),
            "next": self._action(["]", "Shift+Right"], lambda: self.switch_scope(1)),
        }

    def _action(self, keys: list[str], callback: Callable[[], object]) -> QAction:
        action = QAction(self)
        action.setShortcuts([QKeySequence(key) for key in keys])
        action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        action.triggered.connect(lambda _checked=False: callback())
        self.addAction(action)
        return action

    # ------------------------------------------------------------------ choosing

    def reset(self) -> None:
        """Another game or league: the tables, and what they are compared with, start over."""
        had_focus = self._focus_is_inside()
        self._board.clear()
        self._baseline = {None: _positions(self.controller.ranking())}
        self._scopes = [None, *self.controller.matchdays()]
        self._scope = 0
        self._apply()
        if self.isVisible() and had_focus:
            self.focus_player(None)

    def show_scope(self, matchday_id: int | None) -> None:
        index = next(
            (
                i
                for i, scope in enumerate(self._scopes)
                if (scope.id if scope else None) == matchday_id
            ),
            0,
        )
        if index != self._scope:
            self._scope = index
            self._apply()

    def switch_scope(self, step: int) -> None:
        """Walk through the overall table and the matchdays without leaving the page."""
        if len(self._scopes) < 2:
            self._notify("Tabel kolejek jeszcze nie ma")
            return
        self._scope = (self._scope + step) % len(self._scopes)
        self._apply()

    def _refresh_scopes(self, *, settle: bool = True) -> None:
        """New matchdays may have come in: keep looking at the table that is on screen."""
        current = self.scope_id
        self._scopes = [None, *self.controller.matchdays()]
        index = next(
            (i for i, scope in enumerate(self._scopes) if (scope.id if scope else None) == current),
            None,
        )
        if index is None:
            self._scope = 0
            self._apply(settle=settle)
        else:
            self._scope = index
            self._refresh_chrome()

    # ---------------------------------------------------------------- updating

    def _entries(self) -> tuple[RankingEntry, ...]:
        return self.controller.ranking(self.scope_id)

    def _apply(self, *, settle: bool = True) -> None:
        """Bring the cards in line with the table: change what changed, slide who moved.

        With ``settle`` off the cards are told where to go but not sent yet, which is how the page
        waits a moment after it appears before the movement it missed is played.
        """
        entries = self._entries()
        board = self._board
        scope = self.scope_id
        fresh = not board.rows
        seen = self.isVisible()

        wanted = {entry.player_id for entry in entries}
        for player_id in [pid for pid in board.rows if pid not in wanted]:
            board.remove_row(player_id)

        was = self._baseline.get(scope)
        active = self.controller.active_player()
        for entry in entries:
            delta = was.get(entry.player_id, entry.position) - entry.position if was else 0
            row = board.rows.get(entry.player_id)
            if row is None:
                row = RankingRow(entry, is_me=bool(active and active.id == entry.player_id))
                row.activated.connect(self._activate)
                row.navigate.connect(self._navigate)
                row.focused.connect(self._reveal)
                board.add_row(row)
                row.update_entry(entry, delta)
            else:
                row.update_entry(entry, delta, animate=seen)

        board.set_order([entry.player_id for entry in entries])
        if fresh:
            board.arrange(animate=False)
        elif seen and settle:
            board.arrange(animate=True)

        # Out of sight nothing is acknowledged: the movement waits for the page to be opened.
        if seen or was is None:
            self._baseline[scope] = _positions(entries)
        self._refresh_chrome()

    def _mark_me(self) -> None:
        active = self.controller.active_player()
        for player_id, row in self._board.rows.items():
            row.set_me(bool(active and active.id == player_id))

    def _on_settings_changed(self, event: SettingsChanged) -> None:
        if event.key == ACTIVE_LEAGUE:
            self.reset()  # another league has other matchdays, and other tables

    def _refresh_chrome(self) -> None:
        scope = self._scopes[self._scope]
        league = self.controller.league()
        where = f"{league[0]} {league[1]}" if league else "brak ligi"
        self._title.setText(
            "Ranking ogólny" if scope is None else f"Ranking kolejki {scope.number}"
        )
        self._position.setText(f"{self._scope + 1}/{len(self._scopes)}")
        self._subtitle.setText(where)
        has_rows = bool(self._board.rows)
        self._empty.setVisible(not has_rows)
        self._scroll.setVisible(has_rows)
        several = len(self._scopes) > 1
        for button in (self._previous, self._next):
            button.setEnabled(several)
        for action in self._actions.values():
            action.setEnabled(several)

    # ------------------------------------------------------------------ the keys

    def _activate(self, player_id: int) -> None:
        self._open_profile(player_id)

    def _navigate(self, player_id: int, dx: int, dy: int) -> None:
        if dx:
            self.switch_scope(dx)
        if dy:
            order = self._board.order
            target = max(0, min(len(order) - 1, order.index(player_id) + dy))
            self._board.rows[order[target]].setFocus(Qt.FocusReason.TabFocusReason)

    def _reveal(self, player_id: int) -> None:
        """The page follows the cursor, so a long table never leaves it out of sight."""
        row = self._board.rows.get(player_id)
        if row is not None:
            reveal(self._scroll, row)

    def focus_player(self, player_id: int | None) -> None:
        """Put the cursor on a player's card, or on the one holding the keyboard."""
        rows = self.rows
        if not rows:
            self.setFocus()
            return
        if player_id is None:
            active = self.controller.active_player()
            player_id = active.id if active else None
        row = self._board.rows.get(player_id) if player_id is not None else None
        (row or rows[0]).setFocus(Qt.FocusReason.TabFocusReason)

    def _focus_is_inside(self) -> bool:
        focus = QApplication.focusWidget()
        return focus is not None and self.isAncestorOf(focus)

    # -------------------------------------------------------------- visibility

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().showEvent(event)
        self._refresh_scopes(settle=False)
        self._apply(settle=False)  # what came in while the page was away
        if not self._focus_is_inside():
            self.focus_player(None)
        QTimer.singleShot(SLIDE_DELAY_MS, self._settle)

    def _settle(self) -> None:
        if self.isVisible():
            self._board.arrange(animate=True)
