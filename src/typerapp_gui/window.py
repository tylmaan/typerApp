"""The main window: a header with the player, a sidebar with the pages, and the page itself.

All game logic stays behind the :class:`~typerapp_core.session.Session`; this module only draws
what the controller reports and passes on what the player does. It listens to the core's events
through the bridge, which is also how it stays correct when results arrive from a worker thread.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from typerapp_core.controller import TyperController
from typerapp_core.events import ActivePlayerChanged, DemoModeChanged, SettingsChanged
from typerapp_core.session import Session
from typerapp_gui.bridge import EventBridge
from typerapp_gui.help_dialog import HelpDialog
from typerapp_gui.icon import app_icon
from typerapp_gui.matchday_page import MatchdayPage
from typerapp_gui.profile_page import ProfilePage
from typerapp_gui.ranking_page import RankingPage
from typerapp_gui.settings_page import SettingsPage
from typerapp_gui.sync_runner import SyncRunner
from typerapp_gui.theme import SPACING, set_property
from typerapp_gui.toast import ToastHost
from typerapp_gui.transitions import fade_in, pulse, stop_pulse
from typerapp_text.messages import sync_started, sync_summary, why_cannot_sync

#: The pages in the order of the sidebar, as ``(key, label)``. Ctrl+1 to Ctrl+4 open them.
PAGES: tuple[tuple[str, str], ...] = (
    ("matchday", "Kolejka"),
    ("ranking", "Ranking"),
    ("profile", "Profil"),
    ("settings", "Ustawienia"),
)

SIDEBAR_WIDTH = 200


class TyperWindow(QMainWindow):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self.session = session
        self.bridge = EventBridge(session.events, self)
        self.sync = SyncRunner(self)
        self.sync.finished.connect(self._sync_finished)
        self.sync.failed.connect(self._sync_failed)
        self.sync.running_changed.connect(lambda _running: self._refresh_sync_button())
        self._cancels: list[Callable[[], None]] = []
        self._buttons: dict[str, QPushButton] = {}
        self._pages: dict[str, QWidget] = {}
        self._help: HelpDialog | None = None

        self.setWindowTitle("typerApp")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1000, 600)
        self.resize(1100, 720)

        root = QWidget(self)
        root.setObjectName("root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self._build_sidebar())
        self._stack = QStackedWidget(root)
        body.addWidget(self._stack, 1)
        layout.addLayout(body, 1)
        self.setCentralWidget(root)
        self.toasts = ToastHost(root)

        builders: dict[str, Callable[[], QWidget]] = {
            "matchday": lambda: MatchdayPage(session, self.bridge, self.notify, self.sync_now),
            "ranking": lambda: RankingPage(session, self.bridge, self.open_profile, self.notify),
            "profile": lambda: ProfilePage(session, self.bridge, self.open_matchday, self.notify),
            "settings": lambda: SettingsPage(session, self.bridge, self.notify, self.sync_now),
        }
        for key, _label in PAGES:
            self._pages[key] = builders[key]()
            self._stack.addWidget(self._pages[key])

        self._add_shortcuts()
        self._cancels = [
            self.bridge.subscribe(ActivePlayerChanged, lambda _: self._refresh_player()),
            self.bridge.subscribe(SettingsChanged, lambda _: self._refresh_league()),
            self.bridge.subscribe(DemoModeChanged, lambda _: self._refresh_all()),
        ]
        self.show_page(PAGES[0][0], animate=False)
        self._refresh_all()

    # ------------------------------------------------------------------ access

    @property
    def controller(self) -> TyperController:
        """Whichever game is active: the real one, or the demo while it is switched on."""
        return self.session.controller

    @property
    def demo(self) -> bool:
        return self.session.demo

    @property
    def current_page(self) -> str:
        current = self._stack.currentWidget()
        return next(key for key, page in self._pages.items() if page is current)

    # ------------------------------------------------------------------ layout

    def _build_header(self) -> QFrame:
        header = QFrame(self)
        header.setObjectName("header")
        header.setFixedHeight(56)
        row = QHBoxLayout(header)
        row.setContentsMargins(SPACING * 2, 0, SPACING * 2, 0)
        row.setSpacing(SPACING)

        logo = QLabel("typerApp", header)
        logo.setObjectName("logo")
        self._league = QLabel(header)
        self._league.setProperty("role", "muted")
        self._badge = QLabel("TRYB DEMO", header)
        self._badge.setObjectName("demoBadge")

        self._previous = self._arrow("◀", "Poprzedni gracz (Ctrl+←)", -1)
        self._player = QLabel(header)
        self._player.setObjectName("playerName")
        self._player.setMinimumWidth(110)
        self._player.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._next = self._arrow("▶", "Następny gracz (Ctrl+→)", 1)

        who = QLabel("Gracz", header)
        who.setProperty("role", "muted")

        centre = Qt.AlignmentFlag.AlignVCenter
        row.addWidget(logo, 0, centre)
        row.addWidget(self._league, 0, centre)
        row.addWidget(self._badge, 0, centre)  # a label would otherwise fill the header's height
        row.addStretch(1)
        self._sync_button = QPushButton(header)
        self._sync_button.setProperty("role", "secondary")
        self._sync_button.setToolTip("Pobierz wyniki z internetu (S lub F5)")
        self._sync_button.clicked.connect(lambda _checked=False: self.sync_now())
        row.addWidget(self._sync_button, 0, centre)
        row.addWidget(who, 0, centre)
        row.addWidget(self._previous, 0, centre)
        row.addWidget(self._player, 0, centre)
        row.addWidget(self._next, 0, centre)
        return header

    def _arrow(self, symbol: str, tooltip: str, step: int) -> QToolButton:
        button = QToolButton(self)
        button.setText(symbol)
        button.setToolTip(tooltip)
        button.clicked.connect(lambda _checked=False: self.switch_player(step))
        return button

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame(self)
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        column = QVBoxLayout(sidebar)
        column.setContentsMargins(SPACING, SPACING, SPACING, SPACING)
        column.setSpacing(4)

        group = QButtonGroup(sidebar)
        group.setExclusive(True)
        for number, (key, label) in enumerate(PAGES, start=1):
            button = QPushButton(label, sidebar)
            button.setProperty("role", "nav")
            button.setCheckable(True)
            button.setToolTip(f"{label} (Ctrl+{number})")
            button.clicked.connect(lambda _checked=False, k=key: self.show_page(k))
            group.addButton(button)
            column.addWidget(button)
            self._buttons[key] = button

        column.addStretch(1)
        self._demo_button = QPushButton(sidebar)
        self._demo_button.setProperty("role", "secondary")
        self._demo_button.setToolTip("Tryb demo (Ctrl+D)")
        self._demo_button.clicked.connect(lambda _checked=False: self.toggle_demo())
        column.addWidget(self._demo_button)

        quit_button = QPushButton("Wyjście", sidebar)
        quit_button.setProperty("role", "secondary")
        quit_button.setToolTip("Wyjście (Ctrl+Q)")
        quit_button.clicked.connect(lambda _checked=False: self.close())
        column.addWidget(quit_button)
        return sidebar

    def _add_shortcuts(self) -> None:
        """The same things the buttons do, from the keyboard."""
        for number, (key, _label) in enumerate(PAGES, start=1):
            self._shortcut(f"Ctrl+{number}", lambda k=key: self.show_page(k))
        self._shortcut("Ctrl+Left", lambda: self.switch_player(-1))
        self._shortcut("Ctrl+Right", lambda: self.switch_player(1))
        self._shortcut("Ctrl+D", self.toggle_demo)
        self._shortcut("F5", self.sync_now)
        self._shortcut("F1", self.show_help)  # which also closes the sheet if it is open
        self._shortcut("Ctrl+Q", self.close)

    def _shortcut(self, sequence: str, callback: Callable[[], object]) -> QAction:
        action = QAction(self)
        action.setShortcut(QKeySequence(sequence))
        action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.triggered.connect(lambda _checked=False: callback())
        self.addAction(action)
        return action

    # ----------------------------------------------------------------- actions

    def show_page(self, key: str, *, animate: bool = True) -> None:
        page = self._pages[key]
        self._buttons[key].setChecked(True)
        if self._stack.currentWidget() is page:
            return
        self._stack.setCurrentWidget(page)
        if animate:
            fade_in(page)

    def notify(self, text: str, kind: str = "info") -> None:
        """A short message for the player: it slides into a corner and goes away by itself."""
        self.toasts.post(text, kind)

    def show_help(self) -> None:
        """The cheat sheet of the keys, for the page that is on screen."""
        if self._help is not None:
            self._help.reject()
            return
        dialog = HelpDialog(self.current_page, self)
        self._help = dialog

        def done(_result: int) -> None:
            self._help = None
            dialog.deleteLater()

        dialog.finished.connect(done)
        dialog.open()

    @property
    def matchday_page(self) -> MatchdayPage:
        return self._pages["matchday"]  # type: ignore[return-value]

    @property
    def ranking_page(self) -> RankingPage:
        return self._pages["ranking"]  # type: ignore[return-value]

    @property
    def profile_page(self) -> ProfilePage:
        return self._pages["profile"]  # type: ignore[return-value]

    @property
    def settings_page(self) -> SettingsPage:
        return self._pages["settings"]  # type: ignore[return-value]

    def open_profile(self, player_id: int) -> None:
        """From the ranking to a player's figures. The keyboard's own player is just 'mine'."""
        active = self.controller.active_player()
        self.profile_page.show_player(None if active and active.id == player_id else player_id)
        self.show_page("profile")

    def open_matchday(self, matchday_id: int, player_id: int | None = None) -> None:
        """From a profile to one matchday, with that player's predictions next to the results."""
        self.matchday_page.show_matchday(matchday_id, player_id)
        self.show_page("matchday")

    def switch_player(self, step: int) -> None:
        """Hot-seat: hand the keyboard to the next or previous player."""
        self.controller.switch_player(step)

    def toggle_demo(self) -> None:
        if self.sync.running:
            # The fetch belongs to the real game; its results must not land in the demo's.
            self.notify("Poczekaj, aż skończy się pobieranie wyników")
            return
        if self.session.demo:
            self.session.leave_demo()
        else:
            self.session.enter_demo()

    # -------------------------------------------------------------------- sync

    def sync_now(self, *, force: bool = True, quiet: bool = False) -> None:
        """Fetch the results of the active league in the background.

        ``quiet`` is the fetch at start-up: it says nothing unless something changed.
        """
        controller = self.controller
        if self.sync.running:
            if not quiet:
                self.notify("Pobieranie wyników już trwa")
            return
        if not controller.can_sync():
            if not quiet:
                self.notify(why_cannot_sync(controller, demo=self.demo), "warning")
            return
        if not quiet:
            self.notify(sync_started(controller))
        self.sync.start(controller, force=force, quiet=quiet)

    def sync_on_start(self) -> None:
        """The same quiet fetch the terminal version makes when it starts and the cache is old."""
        if not self.demo and self.controller.should_sync():
            self.sync_now(force=False, quiet=True)

    def _sync_finished(self, changed: int, quiet: bool) -> None:
        if quiet and not changed:
            return
        self.notify(sync_summary(changed))

    def _sync_failed(self, message: str) -> None:
        self.notify(message, "warning")

    def _refresh_sync_button(self) -> None:
        running = self.sync.running
        self._sync_button.setVisible(not self.demo)  # the demo has no source to ask
        self._sync_button.setEnabled(not running)
        self._sync_button.setText("Pobieram…" if running else "⟳  Pobierz wyniki")
        if running:
            pulse(self._sync_button)
        else:
            stop_pulse(self._sync_button)

    # ----------------------------------------------------------------- updates

    def _refresh_all(self) -> None:
        self._refresh_league()
        self._refresh_player()
        self._badge.setVisible(self.demo)
        self._refresh_sync_button()
        self._demo_button.setText("Wyłącz tryb demo" if self.demo else "Tryb demo")
        set_property(self._demo_button, "active", self.demo)

    def _refresh_league(self) -> None:
        league = self.controller.league()
        self._league.setText(f"{league[0]} {league[1]}" if league else "brak ligi")

    def _refresh_player(self) -> None:
        player = self.controller.active_player()
        self._player.setText(player.name if player else "brak graczy")

    def closeEvent(self, event: QCloseEvent) -> None:
        for cancel in self._cancels:
            cancel()
        self.sync.wait()  # the worker uses the database that is about to be closed
        self.matchday_page.shutdown()
        self.ranking_page.shutdown()
        self.profile_page.shutdown()
        self.settings_page.shutdown()
        self.session.close()
        super().closeEvent(event)
