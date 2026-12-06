"""The graphical interface: its bridge, its theme and the main window.

Qt draws offscreen (see ``conftest.py``), so the windows here are real and are driven the way
a player would: by clicking buttons and pressing the shortcuts, not by calling internals.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QPushButton, QToolButton  # noqa: E402

from typerapp_core.controller import TyperController  # noqa: E402
from typerapp_core.demo import seed_demo_data  # noqa: E402
from typerapp_core.events import ActivePlayerChanged, DemoModeChanged, EventBus  # noqa: E402
from typerapp_core.repository import Repository  # noqa: E402
from typerapp_core.session import Session  # noqa: E402
from typerapp_gui.__main__ import parse_args  # noqa: E402
from typerapp_gui.bridge import EventBridge  # noqa: E402
from typerapp_gui.theme import PALETTE, Palette, apply_theme, build_stylesheet  # noqa: E402
from typerapp_gui.transitions import fade_in  # noqa: E402
from typerapp_gui.window import PAGES, TyperWindow  # noqa: E402


@pytest.fixture
def repository() -> Iterator[Repository]:
    with Repository() as repo:
        seed_demo_data(repo)  # a real database that already has players and matchdays in it
        yield repo


@pytest.fixture
def session(repository: Repository) -> Session:
    return Session(TyperController(repository, EventBus()))


@pytest.fixture
def window(qtbot, qapp, session: Session) -> TyperWindow:
    apply_theme(qapp)
    win = TyperWindow(session)
    qtbot.addWidget(win)
    win.show()
    return win


def nav_buttons(win: TyperWindow) -> dict[str, QPushButton]:
    return {b.text(): b for b in win.findChildren(QPushButton) if b.property("role") == "nav"}


def button(win: TyperWindow, text: str) -> QPushButton:
    return next(b for b in win.findChildren(QPushButton) if b.text() == text)


def arrow(win: TyperWindow, symbol: str) -> QToolButton:
    return next(b for b in win.findChildren(QToolButton) if b.text() == symbol)


def trigger(win: TyperWindow, sequence: str) -> None:
    """Fire the action that owns a shortcut, as pressing it would."""
    wanted = QKeySequence(sequence)
    action = next(a for a in win.actions() if a.shortcut() == wanted)
    action.trigger()


# ------------------------------------------------------------------------ bridge


def test_the_bridge_calls_a_handler_at_once_on_the_same_thread(qtbot) -> None:
    bus = EventBus()
    bridge = EventBridge(bus)
    heard: list[object] = []
    bridge.subscribe(ActivePlayerChanged, heard.append)

    bus.publish(ActivePlayerChanged(player=None))

    assert heard == [ActivePlayerChanged(player=None)]  # no event loop needed


def test_the_bridge_hands_a_worker_threads_event_to_the_gui_thread(qtbot) -> None:
    bus = EventBus()
    bridge = EventBridge(bus)
    ran_on: list[int] = []
    bridge.subscribe(DemoModeChanged, lambda event: ran_on.append(threading.get_ident()))

    worker = threading.Thread(target=bus.publish, args=(DemoModeChanged(active=True),))
    worker.start()
    worker.join()

    assert ran_on == []  # queued, not run on the worker
    qtbot.waitUntil(lambda: bool(ran_on), timeout=2000)
    assert ran_on == [threading.get_ident()]  # and it ran here, on the GUI thread


def test_the_bridge_stops_delivering_after_unsubscribing(qtbot) -> None:
    bus = EventBus()
    bridge = EventBridge(bus)
    heard: list[object] = []
    cancel = bridge.subscribe(DemoModeChanged, heard.append)

    cancel()
    bus.publish(DemoModeChanged(active=True))

    assert heard == []


# ------------------------------------------------------------------------- theme


def test_the_stylesheet_is_built_from_the_palette_tokens() -> None:
    sheet = build_stylesheet()

    used = ("background", "surface", "panel", "border", "text", "muted", "accent", "joker")
    for token in used:
        assert getattr(PALETTE, token) in sheet, token


def test_recolouring_the_palette_recolours_the_whole_stylesheet() -> None:
    blue = Palette(accent="#3b82f6", accent_dim="#1d4ed8")

    sheet = build_stylesheet(blue)

    assert "#3b82f6" in sheet and "#1d4ed8" in sheet
    assert PALETTE.accent not in sheet  # no green left behind in a literal


def test_the_palette_is_the_one_the_terminal_version_uses() -> None:
    from pathlib import Path

    tcss = (Path(__file__).parents[1] / "src" / "typerapp_tui" / "app.tcss").read_text(
        encoding="utf-8"
    )
    for colour in (
        PALETTE.accent,
        PALETTE.accent_dim,
        PALETTE.joker,
        PALETTE.muted,
        PALETTE.danger,
    ):
        assert colour in tcss, colour  # the two interfaces stay one product


def test_applying_the_theme_sets_the_style_and_the_stylesheet(qapp, monkeypatch) -> None:
    # Once a stylesheet is set Qt wraps the style in a proxy whose name is empty, so the style
    # cannot be read back; what can be checked is what the application asks for.
    chosen: list[str] = []
    monkeypatch.setattr(qapp, "setStyle", chosen.append)

    apply_theme(qapp)

    assert chosen == ["Fusion"]  # drawn the same on every platform
    assert qapp.styleSheet() == build_stylesheet()


# ------------------------------------------------------------------- transitions


def test_a_fade_leaves_no_graphics_effect_behind(qtbot, window: TyperWindow) -> None:
    page = window._pages["ranking"]

    fade_in(page, duration=30)
    assert page.graphicsEffect() is not None  # while it runs

    qtbot.waitUntil(lambda: page.graphicsEffect() is None, timeout=2000)


# ------------------------------------------------------------------------ window


def test_the_header_shows_the_league_and_the_active_player(window: TyperWindow) -> None:
    assert window._league.text() == "Premier League (demo) " + window.controller.league()[1]
    assert window._player.text() == window.controller.active_player().name
    assert not window._badge.isVisible()


def test_the_sidebar_offers_every_page_and_opens_on_the_first(window: TyperWindow) -> None:
    buttons = nav_buttons(window)

    assert list(buttons) == [label for _, label in PAGES]
    assert window.current_page == PAGES[0][0]
    assert buttons[PAGES[0][1]].isChecked()


def test_clicking_a_page_opens_it_and_marks_it(qtbot, window: TyperWindow) -> None:
    buttons = nav_buttons(window)

    qtbot.mouseClick(buttons["Ranking"], qtbot_left())

    assert window.current_page == "ranking"
    assert buttons["Ranking"].isChecked() and not buttons["Kolejka"].isChecked()


def test_the_shortcuts_open_the_pages(window: TyperWindow) -> None:
    for number, (key, _label) in enumerate(PAGES, start=1):
        trigger(window, f"Ctrl+{number}")
        assert window.current_page == key


def test_switching_players_with_the_arrows_hands_over_the_seat(qtbot, window: TyperWindow) -> None:
    first = window.controller.active_player().name

    qtbot.mouseClick(arrow(window, "▶"), qtbot_left())

    assert window._player.text() != first
    assert window._player.text() == window.controller.active_player().name

    qtbot.mouseClick(arrow(window, "◀"), qtbot_left())
    assert window._player.text() == first  # and back again


def test_the_player_shortcuts_do_the_same(window: TyperWindow) -> None:
    first = window._player.text()

    trigger(window, "Ctrl+Right")
    assert window._player.text() != first

    trigger(window, "Ctrl+Left")
    assert window._player.text() == first


def test_the_arrows_change_nothing_when_there_is_nobody_to_switch_to(qtbot, qapp) -> None:
    # They are not disabled: the core does not announce a player being added, so a disabled
    # state would go stale. Pressing them with one player simply keeps that player.
    with Repository() as repo:
        controller = TyperController(repo, EventBus())
        controller.add_player("Kuba")
        win = TyperWindow(Session(controller))
        qtbot.addWidget(win)

        qtbot.mouseClick(arrow(win, "▶"), qtbot_left())
        qtbot.mouseClick(arrow(win, "◀"), qtbot_left())

        assert win._player.text() == "Kuba"

        controller.add_player("Ala")  # and the second player makes them work, with no refresh
        qtbot.mouseClick(arrow(win, "▶"), qtbot_left())
        assert win._player.text() == "Ala"


def test_an_empty_database_opens_without_players(qtbot, qapp) -> None:
    with Repository() as repo:
        win = TyperWindow(Session(TyperController(repo, EventBus())))
        qtbot.addWidget(win)

        assert win._player.text() == "brak graczy"
        assert win._league.text() == "brak ligi"


# --------------------------------------------------------------------- demo mode


def test_demo_mode_swaps_the_data_and_shows_the_badge(qtbot, window: TyperWindow) -> None:
    real = window.session.real
    assert button(window, "Tryb demo").property("active") in (None, False)

    qtbot.mouseClick(button(window, "Tryb demo"), qtbot_left())

    assert window.demo and window.controller is not real
    assert window._badge.isVisible()
    assert button(window, "Wyłącz tryb demo").property("active") is True


def test_leaving_the_demo_brings_the_real_game_back_untouched(qtbot, window: TyperWindow) -> None:
    real = window.session.real
    before = [(e.player_id, e.points) for e in real.ranking()]

    trigger(window, "Ctrl+D")
    window.controller.add_player("Tylko w demie")
    trigger(window, "Ctrl+D")

    assert not window.demo and window.controller is real
    assert not window._badge.isVisible()
    assert [(e.player_id, e.points) for e in real.ranking()] == before
    assert "Tylko w demie" not in [p.name for p in real.players()]
    assert button(window, "Tryb demo").property("active") is False


def test_a_demo_switched_from_a_worker_thread_reaches_the_window(
    qtbot, window: TyperWindow
) -> None:
    worker = threading.Thread(target=window.session.enter_demo)
    worker.start()
    worker.join()

    qtbot.waitUntil(lambda: window._badge.isVisible(), timeout=2000)
    assert window._demo_button.text() == "Wyłącz tryb demo"


def test_closing_the_window_releases_the_demo_and_stops_listening(
    qtbot, window: TyperWindow
) -> None:
    window.session.enter_demo()
    bus = window.session.events

    window.close()

    assert not window.session.demo  # the in-memory database is gone
    bus.publish(DemoModeChanged(active=True))  # nothing is subscribed any more, so nothing breaks


# ---------------------------------------------------------------------- start-up


def test_the_demo_flag_is_parsed() -> None:
    assert parse_args(["--demo"]).demo is True
    assert parse_args([]).demo is False


def qtbot_left():
    from PySide6.QtCore import Qt

    return Qt.MouseButton.LeftButton
