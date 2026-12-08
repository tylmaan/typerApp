"""The profile page: a player's figures on top, a line for every matchday below.

It follows the player holding the keyboard, unless the ranking sent it to somebody else. Opening
a matchday from here shows that player's predictions next to the results on the matchday page,
which already knows how to do it, so nothing is drawn twice.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from typerapp_core.controller import TyperController
from typerapp_core.events import (
    ActivePlayerChanged,
    DemoModeChanged,
    MatchesUpdated,
    PredictionSaved,
    RankingChanged,
    SettingsChanged,
)
from typerapp_core.ranking import PlayerStats
from typerapp_core.repository import ACTIVE_LEAGUE
from typerapp_core.session import Session
from typerapp_gui.bridge import EventBridge
from typerapp_gui.scrolling import reveal
from typerapp_gui.theme import SPACING
from typerapp_gui.widgets.profile_line import ProfileLine
from typerapp_gui.widgets.stat_tile import StatTile
from typerapp_text.formatting import format_decimal

HINTS = "↑↓ kolejka · Enter lub dwuklik: typy z tej kolejki"


#: ``(key, caption)`` of the tiles, row by row.
TILES: tuple[tuple[str, str], ...] = (
    ("points", "punkty"),
    ("position", "miejsce"),
    ("accuracy", "skuteczność"),
    ("jokers", "joker trafiony"),
    ("exact", "dokładne wyniki"),
    ("difference", "trafione różnice"),
    ("outcome", "trafione rozstrzygnięcia"),
    ("misses", "pudła"),
)
COLUMNS = 4


class ProfilePage(QWidget):
    def __init__(
        self,
        session: Session,
        bridge: EventBridge,
        open_matchday: Callable[[int, int | None], None],
        notify: Callable[[str], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.session = session
        self._open_matchday = open_matchday
        self._notify = notify
        self._chosen: int | None = None
        self._lines: dict[int, ProfileLine] = {}
        self._order: list[int] = []
        self._last_opened: int | None = None

        self._build()
        self._cancels = [
            bridge.subscribe(RankingChanged, lambda _: self._refresh()),
            bridge.subscribe(PredictionSaved, lambda _: self._refresh()),
            bridge.subscribe(MatchesUpdated, lambda _: self._refresh()),
            bridge.subscribe(ActivePlayerChanged, lambda _: self.show_player(None)),
            bridge.subscribe(SettingsChanged, self._on_settings_changed),
            bridge.subscribe(DemoModeChanged, lambda _: self.show_player(None)),
        ]
        self._refresh()

    # ----------------------------------------------------------------- access

    @property
    def controller(self) -> TyperController:
        return self.session.controller

    @property
    def player_id(self) -> int | None:
        if self._chosen is not None:
            return self._chosen
        player = self.controller.active_player()
        return player.id if player else None

    @property
    def is_own(self) -> bool:
        active = self.controller.active_player()
        return self._chosen is None or (active is not None and active.id == self._chosen)

    @property
    def lines(self) -> list[ProfileLine]:
        return [self._lines[matchday_id] for matchday_id in self._order]

    def tile(self, key: str) -> StatTile:
        return self._tiles[key]

    def focused_line(self) -> ProfileLine | None:
        return next((line for line in self.lines if line.hasFocus()), None)

    def shutdown(self) -> None:
        for cancel in self._cancels:
            cancel()
        self._cancels = []

    # ----------------------------------------------------------------- layout

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACING * 2, SPACING * 2, SPACING * 2, SPACING)
        outer.setSpacing(SPACING)

        self._name = QLabel(self)
        self._name.setProperty("role", "title")
        self._whose = QLabel(self)
        self._whose.setProperty("role", "muted")
        outer.addWidget(self._name)
        outer.addWidget(self._whose)

        self._empty = QLabel("Nie ma jeszcze graczy.\nDodaj ich w Ustawieniach.", self)
        self._empty.setProperty("role", "muted")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self._empty, 1)

        self._body = QWidget(self)
        body = QVBoxLayout(self._body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(SPACING)

        grid = QGridLayout()
        grid.setSpacing(SPACING)
        self._tiles: dict[str, StatTile] = {}
        for index, (key, caption) in enumerate(TILES):
            tile = StatTile(caption, self._body)
            self._tiles[key] = tile
            grid.addWidget(tile, index // COLUMNS, index % COLUMNS)
        for column in range(COLUMNS):
            grid.setColumnStretch(column, 1)
        body.addLayout(grid)

        heading = QHBoxLayout()
        title = QLabel("Kolejki", self._body)
        title.setProperty("role", "title")
        self._average = QLabel(self._body)
        self._average.setProperty("role", "muted")
        heading.addWidget(title)
        heading.addStretch(1)
        heading.addWidget(self._average)
        body.addLayout(heading)

        self._scroll = QScrollArea(self._body)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self._column = QVBoxLayout(holder)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(6)
        self._column.addStretch(1)
        self._scroll.setWidget(holder)
        body.addWidget(self._scroll, 1)
        outer.addWidget(self._body, 1)

        self._hints = QLabel(HINTS, self)
        self._hints.setProperty("role", "muted")
        outer.addWidget(self._hints)

    # ----------------------------------------------------------------- choosing

    def show_player(self, player_id: int | None) -> None:
        """Look at somebody in particular, or, with ``None``, at the player at the keyboard."""
        self._chosen = player_id
        self._refresh()

    def _on_settings_changed(self, event: SettingsChanged) -> None:
        if event.key == ACTIVE_LEAGUE:
            self.show_player(None)

    # ----------------------------------------------------------------- updating

    def _refresh(self) -> None:
        player_id = self.player_id
        stats = self.controller.player_stats(player_id) if player_id is not None else None
        has_player = stats is not None
        self._empty.setVisible(not has_player)
        self._body.setVisible(has_player)
        self._hints.setVisible(has_player)
        if stats is None:
            self._name.setText("Profil")
            self._whose.setText("")
            self._drop_lines()
            return

        self._name.setText(stats.entry.player_name)
        self._whose.setText(
            "Gracz przy klawiaturze"
            if self.is_own
            else "Podgląd innego gracza · Ctrl+← lub Ctrl+→ wraca do gracza przy klawiaturze"
        )
        self._fill_tiles(stats)
        self._sync_lines(stats)

    def _fill_tiles(self, stats: PlayerStats) -> None:
        entry = stats.entry
        values = {
            "points": str(entry.points),
            "position": f"{entry.position}.",
            "accuracy": f"{stats.accuracy}%",
            "jokers": f"{stats.jokers_hit} z {stats.jokers_played}",
            "exact": str(entry.exact_hits),
            "difference": str(entry.difference_hits),
            "outcome": str(entry.outcome_hits),
            "misses": str(stats.misses),
        }
        for key, text in values.items():
            self._tiles[key].set_value(text)
        self._average.setText(f"średnio {format_decimal(stats.average_points)} pkt na kolejkę")
        self._tiles["position"].set_highlight(entry.position == 1)

    def _sync_lines(self, stats: PlayerStats) -> None:
        """Change the lines whose numbers changed, and rebuild only when the matchdays did."""
        ids = [row.matchday.id for row in stats.matchdays]
        if ids != self._order:
            had_focus = self._focus_is_inside()
            self._drop_lines()
            for row in stats.matchdays:
                line = ProfileLine(row)
                line.activated.connect(self._activate)
                line.navigate.connect(self._navigate)
                line.focused.connect(self._reveal)
                self._column.insertWidget(self._column.count() - 1, line)
                self._lines[line.matchday_id] = line
                self._order.append(line.matchday_id)
            if self.isVisible() and (had_focus or QApplication.focusWidget() is None):
                self.focus_first()
            return
        for row in stats.matchdays:
            self._lines[row.matchday.id].update_row(row)  # type: ignore[index]

    def _drop_lines(self) -> None:
        for line in self._lines.values():
            self._column.removeWidget(line)
            line.hide()
            line.deleteLater()
        self._lines = {}
        self._order = []

    # ------------------------------------------------------------------ the keys

    def _activate(self, matchday_id: int) -> None:
        self._last_opened = matchday_id
        player_id = self.player_id
        self._open_matchday(matchday_id, None if self.is_own else player_id)

    def _navigate(self, matchday_id: int, dy: int) -> None:
        index = self._order.index(matchday_id)
        target = max(0, min(len(self._order) - 1, index + dy))
        self._lines[self._order[target]].setFocus(Qt.FocusReason.TabFocusReason)

    def _reveal(self, matchday_id: int) -> None:
        line = self._lines.get(matchday_id)
        if line is not None:
            reveal(self._scroll, line)

    def focus_first(self) -> None:
        """Put the cursor on the matchday last looked at, or on the first one."""
        if not self._order:
            self.setFocus()
            return
        wanted = self._last_opened if self._last_opened in self._lines else self._order[0]
        self._lines[wanted].setFocus(Qt.FocusReason.TabFocusReason)

    def _focus_is_inside(self) -> bool:
        focus = QApplication.focusWidget()
        return focus is not None and self.isAncestorOf(focus)

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().showEvent(event)
        self._refresh()
        if not self._focus_is_inside():
            self.focus_first()
