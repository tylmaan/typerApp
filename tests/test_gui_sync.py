"""Fetching results from the window: in the background, from a button or a key."""

from __future__ import annotations

import threading
from datetime import timedelta

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from typerapp_core.controller import TyperController  # noqa: E402
from typerapp_core.demo import seed_demo_data  # noqa: E402
from typerapp_core.events import EventBus  # noqa: E402
from typerapp_core.models import MatchStatus, Score  # noqa: E402
from typerapp_core.providers.base import ProviderUnavailable  # noqa: E402
from typerapp_core.repository import Repository  # noqa: E402
from typerapp_core.session import Session  # noqa: E402
from typerapp_gui.theme import apply_theme, build_stylesheet  # noqa: E402
from typerapp_gui.window import TyperWindow  # noqa: E402

from helpers import FIRST_KICKOFF, FakeProvider, fetched  # noqa: E402

BUTTON = "⟳  Pobierz wyniki"


class GatedProvider(FakeProvider):
    """A source that waits at the gate, so a test can look at the window while it fetches."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.gate = threading.Event()
        self.gate.set()
        self.threads: list[threading.Thread] = []
        self.finished = threading.Event()

    def fetch_season(self, league: str, season: str):
        self.threads.append(threading.current_thread())
        self.gate.wait(timeout=10)
        try:
            return super().fetch_season(league, season)
        finally:
            self.finished.set()


def new_matches(count: int = 2):
    """Matches of a matchday the seeded game does not have yet."""
    return {
        20: [
            fetched(f"Home {i}", f"Away {i}", external_id=f"n{i}", kickoff=FIRST_KICKOFF)
            for i in range(count)
        ]
    }


@pytest.fixture
def provider():
    return GatedProvider(new_matches())


@pytest.fixture
def online(qtbot, qapp, provider):
    """The window of a real game whose results can be fetched from the provider."""
    with Repository() as repo:
        seed_demo_data(repo)
        controller = TyperController(repo, EventBus(), provider=provider)
        if qapp.styleSheet() != build_stylesheet():
            apply_theme(qapp)
        win = TyperWindow(Session(controller))
        qtbot.addWidget(win)
        win.show()
        qtbot.waitExposed(win)
        yield win
        provider.gate.set()
        win.close()


def wait_idle(qtbot, win) -> None:
    qtbot.waitUntil(lambda: not win.sync.running, timeout=5000)


def texts(win) -> list[str]:
    return win.toasts.texts


# ----------------------------------------------------------------- the button


def test_the_button_is_in_the_header_of_a_real_game(online) -> None:
    assert online._sync_button.isVisible()
    assert online._sync_button.text() == BUTTON
    assert online._sync_button.isEnabled()


def test_the_demo_has_no_source_to_ask_so_the_button_goes(online) -> None:
    online.toggle_demo()
    assert not online._sync_button.isVisible()

    online.toggle_demo()
    assert online._sync_button.isVisible()


def test_a_click_fetches_the_results_and_says_how_many_changed(online, qtbot, provider) -> None:
    qtbot.mouseClick(online._sync_button, Qt.MouseButton.LeftButton)

    wait_idle(qtbot, online)
    assert provider.asked == [online.controller.league()]
    assert "Pobieram wyniki z fake…" in texts(online)
    qtbot.waitUntil(lambda: "Zaktualizowano 2 mecze" in texts(online), timeout=3000)
    assert len(online.controller.matchdays()) == 3  # matchday 20 came in


def test_the_fetch_runs_on_a_thread_of_its_own(online, qtbot, provider) -> None:
    online.sync_now()
    wait_idle(qtbot, online)

    assert provider.threads and provider.threads[0] is not threading.main_thread()


def test_while_it_fetches_the_window_still_answers(online, qtbot, provider) -> None:
    provider.gate.clear()

    online.sync_now()

    assert online.sync.running
    assert not online._sync_button.isEnabled()
    assert online._sync_button.text() == "Pobieram…"
    online.show_page("ranking", animate=False)  # the window is not frozen
    assert online.current_page == "ranking"

    provider.gate.set()
    wait_idle(qtbot, online)
    assert online._sync_button.isEnabled() and online._sync_button.text() == BUTTON


def test_the_button_pulses_while_it_waits_and_calms_down_after(online, qtbot, provider) -> None:
    provider.gate.clear()
    online.sync_now()
    assert getattr(online._sync_button, "_pulse", None) is not None

    provider.gate.set()
    wait_idle(qtbot, online)

    assert getattr(online._sync_button, "_pulse", None) is None
    assert online._sync_button.graphicsEffect() is None


def test_a_second_request_while_one_is_running_is_not_started(online, qtbot, provider) -> None:
    provider.gate.clear()
    online.sync_now()

    online.sync_now()

    assert "Pobieranie wyników już trwa" in texts(online)
    provider.gate.set()
    wait_idle(qtbot, online)
    assert len(provider.asked) == 1


def test_a_source_that_fails_is_reported_in_polish_and_can_be_asked_again(
    online, qtbot, provider
) -> None:
    provider.error = ProviderUnavailable("down")

    online.sync_now()
    wait_idle(qtbot, online)

    qtbot.waitUntil(lambda: any("Nie udało się pobrać wyników" in t for t in texts(online)))
    assert online.toasts.toasts[-1].kind == "warning"
    assert online._sync_button.isEnabled()

    provider.error = None
    online.sync_now()
    qtbot.waitUntil(lambda: "Zaktualizowano 2 mecze" in texts(online), timeout=3000)


def test_a_surprise_in_the_worker_is_reported_and_does_not_hang_the_button(
    online, qtbot, provider
) -> None:
    provider.error = RuntimeError("boom")

    online.sync_now()

    qtbot.waitUntil(lambda: "Nie udało się pobrać wyników: boom" in texts(online), timeout=3000)
    wait_idle(qtbot, online)
    assert online._sync_button.isEnabled()


def test_without_a_key_the_click_says_where_to_put_one(qtbot, qapp) -> None:
    with Repository() as repo:
        seed_demo_data(repo)
        win = TyperWindow(Session(TyperController(repo, EventBus())))  # a source that is offline
        qtbot.addWidget(win)
        win.show()

        qtbot.mouseClick(win._sync_button, Qt.MouseButton.LeftButton)

        assert any("FOOTBALL_DATA_API_KEY" in text for text in texts(win))
        assert win.toasts.toasts[-1].kind == "warning"
        assert not win.sync.running


def test_in_the_demo_the_keys_say_what_to_do_instead(online) -> None:
    online.toggle_demo()

    online.sync_now()

    assert any("(W)" in text and "(R)" in text for text in texts(online))


# --------------------------------------------------------------------- the keys


def test_f5_fetches_from_anywhere(online, qtbot, provider) -> None:
    online.show_page("ranking", animate=False)

    qtbot.keyClick(online.ranking_page.focused_row() or online, Qt.Key.Key_F5)

    qtbot.waitUntil(lambda: bool(provider.asked), timeout=3000)


def test_s_fetches_from_the_matchday_page(online, qtbot, provider) -> None:
    qtbot.waitUntil(lambda: QApplication.focusWidget() is not None, timeout=2000)

    qtbot.keyClick(QApplication.focusWidget(), "s")

    qtbot.waitUntil(lambda: bool(provider.asked), timeout=3000)


def test_s_does_nothing_in_the_demo_and_the_hint_does_not_offer_it(online, provider) -> None:
    page = online.matchday_page
    assert "S pobierz wyniki" in page._hints.text()

    online.toggle_demo()

    assert not page._actions["sync"].isEnabled()
    assert "S pobierz" not in page._hints.text()


# ----------------------------------------------------------------- the start-up


def test_at_start_up_a_stale_cache_is_refreshed_quietly(online, qtbot, provider) -> None:
    provider.matches = {}  # nothing new to report

    online.sync_on_start()
    wait_idle(qtbot, online)

    assert provider.asked  # it did fetch
    assert texts(online) == []  # and said nothing, because nothing changed


def test_at_start_up_news_is_still_reported(online, qtbot, provider) -> None:
    online.sync_on_start()
    wait_idle(qtbot, online)

    qtbot.waitUntil(lambda: "Zaktualizowano 2 mecze" in texts(online), timeout=3000)
    assert "Pobieram wyniki z fake…" not in texts(online)


def test_at_start_up_a_fresh_cache_is_left_alone(online, qtbot, provider) -> None:
    online.sync_now()
    wait_idle(qtbot, online)
    provider.asked.clear()
    online.toasts.clear()

    online.sync_on_start()

    assert not online.sync.running
    assert provider.asked == []


def test_at_start_up_the_demo_is_not_asked(online, provider) -> None:
    online.toggle_demo()

    online.sync_on_start()

    assert not online.sync.running
    assert provider.asked == []


# ------------------------------------------------------- the demo and closing the window


def test_the_demo_cannot_be_switched_while_results_are_coming_in(online, qtbot, provider) -> None:
    provider.gate.clear()
    online.sync_now()

    online.toggle_demo()

    assert not online.demo
    assert "Poczekaj, aż skończy się pobieranie wyników" in texts(online)
    provider.gate.set()
    wait_idle(qtbot, online)
    online.toggle_demo()
    assert online.demo


def test_closing_the_window_waits_for_the_fetch_to_end(online, provider) -> None:
    provider.gate.clear()
    online.sync_now()
    threading.Timer(0.3, provider.gate.set).start()

    online.close()

    assert provider.finished.is_set()  # the database was not closed under the worker's feet


def test_picking_a_league_that_can_be_fetched_fetches_it(online, qtbot, provider) -> None:
    online.show_page("settings", animate=False)
    page = online.settings_page

    page.pick_league()
    page.dialog.accept()
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    qtbot.waitUntil(lambda: bool(provider.asked), timeout=3000)


def test_a_result_that_is_fetched_is_stored_and_reported(online, qtbot, provider) -> None:
    matchday = online.controller.current_matchday()
    match = next(
        m for m in online.controller.matches(matchday.id) if m.status is MatchStatus.SCHEDULED
    )
    provider.matches = {
        matchday.number: [
            fetched(
                match.home_team,
                match.away_team,
                status=MatchStatus.FINISHED,
                score=Score(2, 1),
                external_id=match.external_id or "x",
                kickoff=match.kickoff - timedelta(days=5),
            )
        ]
    }
    online.sync_now()
    wait_idle(qtbot, online)

    qtbot.waitUntil(lambda: any("Zaktualizowano" in t for t in texts(online)), timeout=3000)
    assert any(m.score == Score(2, 1) for m in online.controller.matches(matchday.id))
