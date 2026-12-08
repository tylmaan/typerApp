"""The settings page: the rules of the game, where the results come from, and the players.

Every number is saved the moment it changes, as in the terminal version, and saving the rules
recomputes the whole leaderboard, so a change here shows in the ranking straight away. The
things that cannot be undone ask first, in a dialog.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from typerapp_core.controller import TyperController
from typerapp_core.demo import LEAGUE as DEMO_LEAGUE
from typerapp_core.events import (
    ActivePlayerChanged,
    DemoModeChanged,
    SettingsChanged,
    SyncFinished,
)
from typerapp_core.models import ScoringRules
from typerapp_core.repository import ACTIVE_LEAGUE
from typerapp_core.session import Session
from typerapp_gui.bridge import EventBridge
from typerapp_gui.dialogs import Confirm, LeaguePicker, NamePrompt
from typerapp_gui.scrolling import reveal
from typerapp_gui.theme import SPACING
from typerapp_gui.widgets.player_list import PlayerList
from typerapp_gui.widgets.setting_row import SettingRow
from typerapp_text.settings import (
    DEMO_NOTE,
    SECTIONS,
    league_options,
    removal_message,
    remove_data_question,
    source_summary,
)

HINTS = "↑↓ opcja · +− lub ←→ zmień · 0-9 wpisz"
HINTS_PLAYERS = " · A dodaj gracza · U usuń gracza"
HINTS_TAIL = " · R domyślne"


class SettingsPage(QWidget):
    def __init__(
        self,
        session: Session,
        bridge: EventBridge,
        notify: Callable[[str], None],
        after_league_pick: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.session = session
        self._notify = notify
        self._after_league_pick = after_league_pick
        self._dialog: QDialog | None = None
        self._rows: dict[str, SettingRow] = {}

        self._build()
        self._add_actions()
        self._cancels = [
            bridge.subscribe(SettingsChanged, self._on_settings_changed),
            bridge.subscribe(ActivePlayerChanged, lambda _: self._reload_players()),
            bridge.subscribe(DemoModeChanged, lambda _: self._refresh_all()),
            bridge.subscribe(SyncFinished, lambda _: self._refresh_source()),
        ]
        self._refresh_all()

    # ----------------------------------------------------------------- access

    @property
    def controller(self) -> TyperController:
        return self.session.controller

    @property
    def rows(self) -> dict[str, SettingRow]:
        return self._rows

    @property
    def players(self) -> PlayerList:
        return self._players

    @property
    def dialog(self) -> QDialog | None:
        """The dialog that is open, if any."""
        return self._dialog

    def shutdown(self) -> None:
        for cancel in self._cancels:
            cancel()
        self._cancels = []

    # ----------------------------------------------------------------- layout

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACING * 2, SPACING * 2, SPACING * 2, SPACING)
        outer.setSpacing(SPACING)

        title = QLabel("Ustawienia", self)
        title.setProperty("role", "title")
        outer.addWidget(title)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, SPACING, 0)
        column.setSpacing(SPACING)

        rules = self.controller.rules()
        for name, fields in SECTIONS:
            card, body = self._card(name, holder)
            for setting in fields:
                row = SettingRow(setting, getattr(rules, setting.key), card)
                row.changed.connect(self._save_rule)
                row.navigate.connect(self._navigate)
                row.focused.connect(self._reveal)
                body.addWidget(row)
                self._rows[setting.key] = row
            column.addWidget(card)

        card, body = self._card("Źródło wyników", holder)
        self._source = QLabel(card)
        self._source.setWordWrap(True)  # a long league name must not widen the page
        self._last_sync = QLabel(card)
        self._last_sync.setWordWrap(True)
        self._last_sync.setProperty("role", "muted")
        body.addWidget(self._source)
        body.addWidget(self._last_sync)
        self._league_button = self._button("Zmień ligę…", "L", self.pick_league)
        self._remove_button = self._button("Usuń dane ligi", "D", self.remove_league_data)
        body.addLayout(self._line(self._league_button, self._remove_button))
        column.addWidget(card)

        card, body = self._card("Gracze", holder)
        self._players = PlayerList(card)
        self._players.leave_up.connect(self._leave_players)
        self._players.focused.connect(lambda: reveal(self._scroll, self._players))
        body.addWidget(self._players)
        body.addLayout(
            self._line(
                self._button("Dodaj gracza", "A", self.add_player),
                self._button("Usuń gracza", "U", self.delete_player),
            )
        )
        column.addWidget(card)

        column.addLayout(self._line(self._button("Domyślne zasady", "R", self.restore_defaults)))
        column.addStretch(1)
        self._scroll.setWidget(holder)
        outer.addWidget(self._scroll, 1)

        self._hints = QLabel(self)
        self._hints.setProperty("role", "muted")
        outer.addWidget(self._hints)

    def _card(self, title: str, parent: QWidget) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(parent)
        card.setObjectName("card")
        body = QVBoxLayout(card)
        body.setContentsMargins(SPACING, SPACING, SPACING, SPACING)
        body.setSpacing(6)
        heading = QLabel(title.upper(), card)
        heading.setProperty("role", "section")
        body.addWidget(heading)
        return card, body

    def _line(self, *buttons: QPushButton) -> QHBoxLayout:
        line = QHBoxLayout()
        line.setSpacing(SPACING)
        for button in buttons:
            line.addWidget(button)
        line.addStretch(1)
        return line

    def _button(self, text: str, key: str, callback: Callable[[], object]) -> QPushButton:
        button = QPushButton(text, self)
        button.setProperty("role", "secondary")
        button.setToolTip(f"{text.rstrip('…')} ({key})")
        button.clicked.connect(lambda _checked=False: callback())
        return button

    def _add_actions(self) -> None:
        """The keys of the terminal version, for the things the buttons do."""
        self._actions = {
            "add": self._action("A", self.add_player),
            "delete": self._action("U", self.delete_player),
            "league": self._action("L", self.pick_league),
            "remove": self._action("D", self.remove_league_data),
            "restore": self._action("R", self.restore_defaults),
        }

    def _action(self, key: str, callback: Callable[[], object]) -> QAction:
        action = QAction(self)
        action.setShortcut(QKeySequence(key))
        action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        action.triggered.connect(lambda _checked=False: callback())
        self.addAction(action)
        return action

    # ------------------------------------------------------------------ updating

    def _refresh_all(self) -> None:
        self._refresh_rules()
        self._refresh_source()
        self._reload_players()

    def _refresh_rules(self) -> None:
        rules = self.controller.rules()
        for key, row in self._rows.items():
            row.set_value(getattr(rules, key))

    def _refresh_source(self) -> None:
        demo = self.session.demo
        if demo:
            self._source.setText("Tryb demo")
            self._last_sync.setText(DEMO_NOTE)
        else:
            summary = source_summary(self.controller)
            self._source.setText(f"Liga: {summary.league} · źródło: {summary.source}")
            self._last_sync.setText(summary.last_sync)
        # The league and its data belong to the real game, so the demo hides both.
        for button in (self._league_button, self._remove_button):
            button.setVisible(not demo)
        self._actions["league"].setEnabled(not demo)
        self._actions["remove"].setEnabled(not demo)
        league = "" if demo else " · L liga"
        data = "" if demo else " · D usuń dane ligi"
        self._hints.setText(HINTS + league + HINTS_PLAYERS + data + HINTS_TAIL)

    def _reload_players(self) -> None:
        active = self.controller.active_player()
        self._players.load(self.controller.players(), active.id if active else None)

    def _on_settings_changed(self, event: SettingsChanged) -> None:
        if event.key == ACTIVE_LEAGUE:
            self._refresh_source()
        else:
            self._refresh_rules()  # somebody else changed the rules, or they were restored

    # ------------------------------------------------------------------ the rules

    def _save_rule(self, key: str, value: int) -> None:
        try:
            self.controller.save_rules(replace(self.controller.rules(), **{key: value}))
        except ValueError as error:
            self._notify(f"Nieprawidłowa wartość: {error}")
            self._refresh_rules()

    def restore_defaults(self) -> None:
        self._ask(
            Confirm("Przywrócić domyślne zasady punktacji?", "Tak, przywróć", self.window()),
            lambda _dialog: self._restore_defaults(),
        )

    def _restore_defaults(self) -> None:
        self.controller.save_rules(ScoringRules())
        self._refresh_rules()
        self._notify("Przywrócono domyślne zasady")

    # --------------------------------------------------------------- the players

    def add_player(self) -> None:
        self._ask(
            NamePrompt("Jak nazywa się nowy gracz?", "imię", self.window()),
            self._add_player,
        )

    def _add_player(self, dialog: QDialog) -> None:
        name = dialog.value if isinstance(dialog, NamePrompt) else ""
        if not name:
            return
        try:
            self.controller.add_player(name)
        except ValueError:
            self._notify("Taki gracz już istnieje")
            return
        self._reload_players()
        self._notify(f"Dodano gracza {name}")

    def delete_player(self) -> None:
        player_id = self._players.selected_id()
        if player_id is None:
            self._notify("Wybierz gracza na liście")
            return
        player = self.controller.player(player_id)
        if player is None:
            return
        self._ask(
            Confirm(f"Usunąć gracza {player.name} razem z jego typami?", parent=self.window()),
            lambda _dialog: self._delete_player(player_id),
        )

    def _delete_player(self, player_id: int) -> None:
        self.controller.delete_player(player_id)
        self._reload_players()
        self._notify("Gracz usunięty")

    # ---------------------------------------------------------- league and its data

    def pick_league(self) -> None:
        if self.session.demo:
            return
        league = self.controller.league()
        current = f"{league[0]}|{league[1]}" if league else None
        self._ask(
            LeaguePicker(league_options(self.controller), current, self.window()),
            self._pick_league,
        )

    def _pick_league(self, dialog: QDialog) -> None:
        chosen = dialog.chosen if isinstance(dialog, LeaguePicker) else None
        if chosen is None:
            return
        self.controller.set_league(chosen.league, chosen.season)
        self._refresh_source()
        self._notify(f"Liga: {chosen.league}")
        if self._after_league_pick and self.controller.can_sync():
            self._after_league_pick()

    def remove_league_data(self) -> None:
        """Clears out the league that is active. For the demo one that includes its players."""
        if self.session.demo:
            return
        controller = self.controller
        league = controller.league()
        if league is None:
            self._notify("Najpierw wybierz ligę")
            return
        if league[0] == DEMO_LEAGUE and not controller.has_demo_data():
            self._notify("Nie ma już danych demo")
            return
        self._ask(
            Confirm(remove_data_question(*league), "Tak, usuń", self.window()),
            lambda _dialog: self._remove_league_data(),
        )

    def _remove_league_data(self) -> None:
        controller = self.controller
        league = controller.league()
        if league is None:
            return
        if league[0] == DEMO_LEAGUE:
            matchdays, players = controller.remove_demo_data()
        else:
            matchdays, players = controller.remove_league(*league), 0
        self._reload_players()
        self._refresh_source()
        self._notify(removal_message(league[0], matchdays, players))

    # -------------------------------------------------------------------- dialogs

    def _ask(self, dialog: QDialog, on_accept: Callable[[QDialog], None]) -> None:
        """Open a dialog without blocking, and hand it to ``on_accept`` if answered with a yes."""
        if self._dialog is not None:
            self._dialog.reject()
        self._dialog = dialog

        def done(result: int) -> None:
            self._dialog = None
            if result == QDialog.DialogCode.Accepted:
                on_accept(dialog)
            dialog.deleteLater()

        dialog.finished.connect(done)
        dialog.open()

    # ------------------------------------------------------------------ the keys

    def _navigate(self, key: str, dy: int) -> None:
        keys = list(self._rows)
        index = keys.index(key) + dy
        if index < 0:
            return
        if index >= len(keys):
            self._players.setFocus(Qt.FocusReason.TabFocusReason)
            if self._players.count() and self._players.currentRow() < 0:
                self._players.setCurrentRow(0)
            return
        self._rows[keys[index]].field.setFocus(Qt.FocusReason.TabFocusReason)

    def _reveal(self, key: str) -> None:
        """The page follows the cursor, so the numbers further down never stay out of sight."""
        row = self._rows.get(key)
        if row is not None:
            reveal(self._scroll, row)

    def _leave_players(self) -> None:
        last = list(self._rows.values())[-1]
        last.field.setFocus(Qt.FocusReason.TabFocusReason)

    def focus_first(self) -> None:
        first = next(iter(self._rows.values()), None)
        if first is not None:
            first.field.setFocus(Qt.FocusReason.TabFocusReason)

    def _focus_is_inside(self) -> bool:
        focus = QApplication.focusWidget()
        return focus is not None and self.isAncestorOf(focus)

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().showEvent(event)
        self._refresh_all()  # whatever changed elsewhere while the page was away
        if not self._focus_is_inside():
            self.focus_first()
