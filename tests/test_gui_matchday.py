"""The matchday page and its pieces, driven the way a player drives them.

Keys are sent to whatever has the focus, and the buttons are clicked, so what is tested is what
the player gets and not how the page happens to be built inside.
"""

from __future__ import annotations

import threading
from datetime import timedelta

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget  # noqa: E402

from typerapp_core.models import MatchStatus, Score, ScoringRules  # noqa: E402
from typerapp_core.repository import ACTIVE_LEAGUE  # noqa: E402
from typerapp_core.session import Session  # noqa: E402
from typerapp_gui.matchday_page import MatchdayPage  # noqa: E402
from typerapp_gui.widgets.match_row import AWAY, HOME  # noqa: E402
from typerapp_gui.widgets.score_field import MAX_GOALS, ScoreField  # noqa: E402
from typerapp_gui.window import TyperWindow  # noqa: E402

# --------------------------------------------------------------------------- helpers


def type_keys(qtbot, text: str) -> None:
    """Press keys one after another on whatever has the focus, as a player at the keyboard."""
    for character in text:
        qtbot.keyClick(QApplication.focusWidget(), character)


def press(
    qtbot, key: Qt.Key, modifier: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier
) -> None:
    qtbot.keyClick(QApplication.focusWidget(), key, modifier)


def notice(window: TyperWindow) -> str:
    return window.toasts.latest


def predictions(window: TyperWindow) -> dict:
    page = window.matchday_page
    return window.controller.predictions(page.matchday_id)


def go_to(page: MatchdayPage, number: int) -> None:
    """Walk to a matchday by number, the way the arrows would."""
    for _ in range(len(page._matchdays)):
        if page.controller.matchday(page.matchday_id).number == number:
            return
        page.switch_matchday(-1)
    raise AssertionError(f"no matchday {number}")


@pytest.fixture
def page(window: TyperWindow) -> MatchdayPage:
    return window.matchday_page


# ---------------------------------------------------------------------- score field


def test_a_digit_sets_the_value_and_says_so(qtbot) -> None:
    field = ScoreField()
    qtbot.addWidget(field)
    field.show()
    field.setFocus()
    with qtbot.waitSignals([field.changed, field.entered], timeout=1000):
        qtbot.keyClick(field, "7")

    assert field.value == 7


def test_the_next_digit_replaces_the_value_instead_of_extending_it(qtbot) -> None:
    field = ScoreField()
    qtbot.addWidget(field)
    field.show()

    qtbot.keyClick(field, "4")
    qtbot.keyClick(field, "9")

    assert field.value == 9  # a score is one number, and goals are not typed as 49


def test_plus_and_minus_nudge_and_stop_at_the_ends(qtbot) -> None:
    field = ScoreField()
    qtbot.addWidget(field)
    field.show()

    qtbot.keyClick(field, "-")
    assert field.value == 0  # never below zero, and a first minus still makes it a number

    for _ in range(MAX_GOALS + 5):
        qtbot.keyClick(field, "+")
    assert field.value == MAX_GOALS


def test_a_value_set_by_the_core_is_not_announced_as_an_edit(qtbot) -> None:
    field = ScoreField()
    qtbot.addWidget(field)
    seen: list[int] = []
    field.changed.connect(seen.append)

    field.set_value(3)

    assert field.value == 3 and seen == []


def test_a_locked_field_refuses_every_way_of_changing_it(qtbot) -> None:
    field = ScoreField()
    qtbot.addWidget(field)
    field.show()
    field.set_value(2)
    field.set_editable(False)
    locked: list[bool] = []
    field.locked.connect(lambda: locked.append(True))

    qtbot.keyClick(field, "5")
    qtbot.keyClick(field, "+")

    assert field.value == 2
    assert len(locked) == 2


def test_the_arrow_keys_ask_to_move_and_change_nothing(qtbot) -> None:
    field = ScoreField()
    qtbot.addWidget(field)
    field.show()
    field.set_value(4)
    moves: list[tuple[int, int]] = []
    field.navigate.connect(lambda dx, dy: moves.append((dx, dy)))

    for key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
        qtbot.keyClick(field, key)

    assert moves == [(-1, 0), (1, 0), (0, -1), (0, 1)]
    assert field.value == 4


def test_a_window_shortcut_is_left_alone_by_the_field(qtbot) -> None:
    # Ctrl+2 opens a page and Ctrl+Left switches the player. The field must not eat them.
    field = ScoreField()
    qtbot.addWidget(field)
    field.show()
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier, "2")

    field.keyPressEvent(event)

    assert not event.isAccepted()
    assert field.value is None


def beside_another_widget(qtbot) -> tuple[QWidget, ScoreField, QLineEdit]:
    """A field in a window with something else that takes the focus first, as in the page.

    Alone in its window a field gets the focus the moment it is shown, which is not the
    situation the page puts it in.
    """
    window = QWidget()
    layout = QVBoxLayout(window)
    other = QLineEdit()
    field = ScoreField()
    layout.addWidget(other)
    layout.addWidget(field)
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    qtbot.waitActive(window)
    other.setFocus()
    qtbot.waitUntil(other.hasFocus, timeout=2000)  # focus events arrive a moment later
    return window, field, other  # the caller must keep the window alive


def test_the_arrows_for_the_mouse_show_up_only_when_they_can_be_used(qtbot) -> None:
    _window, field, other = beside_another_widget(qtbot)
    assert not field._up.isVisible()  # nothing under the pointer, no focus

    field.setFocus()
    qtbot.waitUntil(field.hasFocus, timeout=2000)
    assert field._up.isVisible() and field._down.isVisible()

    other.setFocus()
    qtbot.waitUntil(other.hasFocus, timeout=2000)
    assert not field._up.isVisible()  # and they go away with the focus

    field.set_editable(False)
    field.setFocus()
    qtbot.waitUntil(field.hasFocus, timeout=2000)
    assert not field._up.isVisible()  # a locked field has nothing to offer


def test_clicking_the_arrows_changes_the_value(qtbot) -> None:
    field = ScoreField()
    qtbot.addWidget(field)
    field.show()
    field.setFocus()

    qtbot.mouseClick(field._up, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(field._up, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(field._down, Qt.MouseButton.LeftButton)

    assert field.value == 1


def test_clicking_a_field_gives_it_the_focus(qtbot) -> None:
    _window, field, other = beside_another_widget(qtbot)
    assert other.hasFocus() and not field.hasFocus()

    qtbot.mouseClick(field, Qt.MouseButton.LeftButton)

    qtbot.waitUntil(field.hasFocus, timeout=2000)
    assert not other.hasFocus()


# ------------------------------------------------------------------ opening the page


def test_the_page_opens_on_the_matchday_that_is_still_to_play(window, page) -> None:
    controller = window.controller

    assert page.matchday_id == controller.current_matchday().id
    assert page._title.text() == f"Kolejka {controller.current_matchday().number}"
    assert len(page.rows) == 5
    assert all(row.editable for row in page.rows)
    assert {row._status.text() for row in page.rows} == {"zaplanowany"}


def test_the_cursor_waits_on_the_first_match_with_nothing_typed(window, page) -> None:
    row = page.focused_row()

    assert row is page.rows[0]
    assert row.home_field.hasFocus()


def test_every_row_keeps_its_columns_in_the_same_place(window, page) -> None:
    # A hidden tick or star used to drag the fields of one row away from the others.
    first, *others = page.rows
    first.apply(window.controller.save_prediction(first.match_id, 1, 0))

    columns = {
        (row.home_field.x(), row.away_field.x(), row._status.x(), row._joker_button.x())
        for row in page.rows
    }
    assert len(columns) == 1


def test_an_empty_database_shows_that_there_is_nothing_to_play(qtbot, qapp) -> None:
    from typerapp_core.controller import TyperController
    from typerapp_core.events import EventBus
    from typerapp_core.repository import Repository

    with Repository() as repo:
        win = TyperWindow(Session(TyperController(repo, EventBus())))
        qtbot.addWidget(win)
        win.show()

        page = win.matchday_page

        assert page.matchday_id is None and page.rows == []
        assert not page._empty.isHidden()
        assert page._scroll.isHidden() and page._countdown.isHidden()
        assert page._title.text() == "Kolejka"


# ---------------------------------------------------------------------- typing a score


def test_two_digits_fill_a_match_and_the_cursor_moves_on(qtbot, window, page) -> None:
    first, second = page.rows[:2]

    type_keys(qtbot, "21")

    saved = predictions(window)[first.match_id]
    assert (saved.home_goals, saved.away_goals) == (2, 1)
    assert (first.home, first.away) == (2, 1)
    assert first.saved and not first._saved_mark.isHidden()
    assert second.home_field.hasFocus()  # the next match, ready for its home goals


def test_the_first_digit_alone_saves_nothing_and_moves_to_the_away_goals(
    qtbot, window, page
) -> None:
    first = page.rows[0]

    type_keys(qtbot, "3")

    assert predictions(window) == {}
    assert not first.saved
    assert first.away_field.hasFocus()


def test_a_whole_matchday_takes_two_keystrokes_a_match(qtbot, window, page) -> None:
    type_keys(qtbot, "2111021033")

    assert len(predictions(window)) == 5
    assert [(r.home, r.away) for r in page.rows] == [(2, 1), (1, 1), (0, 2), (1, 0), (3, 3)]
    assert "Wytypowano 5 z 5 meczów" in page._summary.text()


def test_the_cursor_stays_on_the_last_match_when_there_is_no_next_one(qtbot, window, page) -> None:
    page.rows[-1].focus_field(HOME)

    type_keys(qtbot, "21")

    assert page.rows[-1].away_field.hasFocus()  # nowhere to go, so it stays and nothing breaks


def test_the_cursor_skips_matches_that_take_no_predictions(qtbot, window, page) -> None:
    window.controller.enter_result(page.rows[1].match_id, Score(1, 1))  # the second is played
    qtbot.waitUntil(lambda: not page.rows[1].editable, timeout=2000)
    page.rows[0].focus_field(HOME)

    type_keys(qtbot, "21")

    assert page.rows[2].home_field.hasFocus()  # straight past the one that was played


def test_plus_and_minus_fill_a_score_without_digits(qtbot, window, page) -> None:
    row = page.rows[0]
    row.focus_field(HOME)

    type_keys(qtbot, "+")
    press(qtbot, Qt.Key.Key_Right)
    type_keys(qtbot, "++")

    saved = predictions(window)[row.match_id]
    assert (saved.home_goals, saved.away_goals) == (1, 2)


def test_a_correction_overwrites_the_prediction(qtbot, window, page) -> None:
    row = page.rows[0]
    type_keys(qtbot, "21")
    row.focus_field(HOME)

    type_keys(qtbot, "03")

    assert len(predictions(window)) == 1
    saved = predictions(window)[row.match_id]
    assert (saved.home_goals, saved.away_goals) == (0, 3)


def test_the_arrow_keys_move_between_fields_and_matches(qtbot, window, page) -> None:
    first, second = page.rows[:2]
    first.focus_field(HOME)

    press(qtbot, Qt.Key.Key_Right)
    assert first.away_field.hasFocus()
    press(qtbot, Qt.Key.Key_Right)
    assert first.away_field.hasFocus()  # the edge of the row

    press(qtbot, Qt.Key.Key_Down)
    assert second.away_field.hasFocus()  # same column, next match
    press(qtbot, Qt.Key.Key_Left)
    assert second.home_field.hasFocus()
    press(qtbot, Qt.Key.Key_Up)
    press(qtbot, Qt.Key.Key_Up)
    assert first.home_field.hasFocus()  # and the top of the list stops there


def test_the_focused_card_is_marked(window, page) -> None:
    first, second = page.rows[:2]
    first.focus_field(HOME)
    assert first.property("active") is True and not second.property("active")

    second.focus_field(AWAY)
    assert second.property("active") is True and not first.property("active")


def test_a_refused_save_tells_the_player_and_puts_the_card_back(qtbot, window, page) -> None:
    # The deadline passed since the page last looked, so the row still believes it can take a
    # score. The controller says no, and the card must not keep a number nobody stored.
    deadline = window.controller.deadline(page.matchday_id)
    window.controller.clock = lambda: deadline + timedelta(minutes=1)
    page.rows[0].focus_field(HOME)

    type_keys(qtbot, "21")

    assert "zamknięte" in notice(window)
    assert predictions(window) == {}
    assert page.rows[0].home is None and not page.rows[0].saved


# ----------------------------------------------------------------------------- joker


def test_j_puts_the_joker_on_the_match_with_the_cursor(qtbot, window, page) -> None:
    first = page.rows[0]
    type_keys(qtbot, "21")
    first.focus_field(HOME)

    qtbot.keyClick(QApplication.focusWidget(), "j")

    assert first.joker and predictions(window)[first.match_id].joker
    assert f"joker na meczu {first.match.home_team} – {first.match.away_team}" in (
        page._summary.text()
    )  # the match, not just one of its teams


def test_the_joker_moves_when_it_is_put_somewhere_else(qtbot, window, page) -> None:
    first, second = page.rows[:2]
    type_keys(qtbot, "2111")
    first.focus_field(HOME)
    qtbot.keyClick(QApplication.focusWidget(), "j")

    qtbot.mouseClick(second._joker_button, Qt.MouseButton.LeftButton)  # and with the mouse

    assert second.joker and not first.joker  # only one per matchday
    assert [m for m, p in predictions(window).items() if p.joker] == [second.match_id]


def test_the_joker_can_be_taken_off_again(qtbot, window, page) -> None:
    first = page.rows[0]
    type_keys(qtbot, "21")
    qtbot.mouseClick(first._joker_button, Qt.MouseButton.LeftButton)
    assert first.joker

    qtbot.mouseClick(first._joker_button, Qt.MouseButton.LeftButton)

    assert not first.joker and not predictions(window)[first.match_id].joker


def test_correcting_a_score_keeps_the_joker_on_it(qtbot, window, page) -> None:
    first = page.rows[0]
    type_keys(qtbot, "21")
    qtbot.mouseClick(first._joker_button, Qt.MouseButton.LeftButton)
    first.focus_field(HOME)

    type_keys(qtbot, "30")

    assert first.joker and predictions(window)[first.match_id].joker


def test_the_joker_needs_a_score_first(qtbot, window, page) -> None:
    empty = page.rows[0]
    empty.focus_field(HOME)

    qtbot.keyClick(QApplication.focusWidget(), "j")

    assert not empty.joker
    assert "Najpierw wytypuj" in notice(window)
    assert not empty._joker_button.isEnabled()  # and the star says so too


def test_the_joker_key_does_nothing_once_the_deadline_has_passed(window, page) -> None:
    deadline = window.controller.deadline(page.matchday_id)
    window.controller.clock = lambda: deadline + timedelta(minutes=1)

    page._refresh_countdown()  # it ticks on its own once a second

    assert not page._actions["joker"].isEnabled()


# ------------------------------------------------------------------------ other players


def test_switching_the_player_refills_the_same_cards(qtbot, window, page) -> None:
    before = list(page.rows)
    assert all(not row.saved for row in before)  # Kuba has typed nothing yet

    qtbot.keyClick(window, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)

    assert page.rows == before  # the same widgets, not new ones
    assert window.controller.active_player().name != "Kuba"
    assert any(row.saved for row in page.rows)  # somebody who had typed
    assert page._whose.text() == f"Typy: {window.controller.active_player().name}"


def test_somebody_elses_card_is_read_only(qtbot, window, page) -> None:
    other = next(
        p for p in window.controller.players() if p.id != window.controller.active_player().id
    )

    page.show_matchday(page.matchday_id, player_id=other.id)

    assert not page.is_own
    assert all(not row.editable for row in page.rows)
    assert not page._actions["joker"].isEnabled()
    assert "tylko do podglądu" in page._whose.text()
    assert "typy innego gracza" in page._hints.text()

    page.rows[0].focus_field(HOME)
    type_keys(qtbot, "5")
    assert "innego gracza" in notice(window)
    assert other.id not in {p.player_id for p in predictions(window).values()}


# ------------------------------------------------------------- moving between matchdays


def test_the_arrows_walk_through_the_matchdays_and_wrap_around(qtbot, window, page) -> None:
    ids = [day.id for day in page._matchdays]
    start = page.matchday_id
    assert len(ids) == 2

    qtbot.mouseClick(page._previous, Qt.MouseButton.LeftButton)
    assert page.matchday_id != start
    assert page._position.text() == f"{ids.index(page.matchday_id) + 1}/2"

    qtbot.mouseClick(page._previous, Qt.MouseButton.LeftButton)
    assert page.matchday_id == start  # two matchdays, so it comes back round


def test_the_keys_walk_through_the_matchdays(qtbot, window, page) -> None:
    start = page.matchday_id

    qtbot.keyClick(QApplication.focusWidget(), "[")
    assert page.matchday_id != start

    qtbot.keyClick(QApplication.focusWidget(), "]")
    assert page.matchday_id == start

    press(qtbot, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    assert page.matchday_id != start
    press(qtbot, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert page.matchday_id == start


def test_a_single_matchday_cannot_be_walked_away_from(qtbot, window, page) -> None:
    keep, drop = page._matchdays[1].id, page._matchdays[0].id
    window.controller.repository.delete_matchday(drop)
    page.show_matchday(keep)  # the list is read again, and now there is only one
    assert len(page._matchdays) == 1

    page.switch_matchday(1)

    assert "jedyna kolejka" in notice(window)
    assert not page._previous.isEnabled() and not page._next.isEnabled()


# ------------------------------------------------------------- a matchday that is over


def test_a_finished_matchday_takes_no_typing_and_says_why(qtbot, window, page) -> None:
    go_to(page, 12)
    row = page.rows[0]
    before = (row.home, row.away)
    row.focus_field(HOME)

    type_keys(qtbot, "9")

    assert (row.home, row.away) == before
    assert "zakończona" in notice(window)
    assert not page._actions["joker"].isEnabled()
    assert "kolejka zakończona" in page._hints.text()
    assert "0-9" not in page._hints.text()  # no longer advertised


def test_the_notice_is_not_repeated_for_every_key_pressed(qtbot, window, page) -> None:
    go_to(page, 12)
    page.rows[0].focus_field(HOME)
    type_keys(qtbot, "1")
    window.toasts.clear()

    type_keys(qtbot, "234")

    assert notice(window) == ""  # the first one said it; the rest keep quiet


def test_a_finished_matchday_shows_what_each_prediction_was_worth(window, page) -> None:
    go_to(page, 12)

    for row in page.rows:
        assert row.match.is_settled
        assert row._result.text() == str(row.match.score)
        assert row._status.text() == "zakończony"
        assert row.points is not None
        assert row._points_label.text() == f"+{row.points}"
    assert any(row.points for row in page.rows)  # somebody scored something


def test_closed_predictions_are_red_in_every_closed_matchday(window, page) -> None:
    assert page._countdown.property("state") != "closed"

    go_to(page, 12)

    assert page._countdown.text() == "Typowanie zamknięte"
    assert page._countdown.property("state") == "closed"


# --------------------------------------------------------------------- the countdown


def test_the_countdown_gets_louder_the_closer_the_deadline(window, page) -> None:
    controller = window.controller
    deadline = controller.deadline(page.matchday_id)

    states = {}
    for label, left in (
        ("far", timedelta(days=1)),
        ("soon", timedelta(minutes=30)),
        ("urgent", timedelta(minutes=2)),
        ("closed", -timedelta(minutes=1)),
    ):
        controller.clock = lambda left=left: deadline - left
        page._refresh_countdown()
        states[label] = page._countdown.property("state")

    assert states == {"far": "open", "soon": "soon", "urgent": "urgent", "closed": "closed"}


def test_the_countdown_breathes_only_in_the_last_minutes(window, page) -> None:
    controller = window.controller
    deadline = controller.deadline(page.matchday_id)

    controller.clock = lambda: deadline - timedelta(minutes=30)
    page._refresh_countdown()
    assert getattr(page._countdown, "_pulse", None) is None

    controller.clock = lambda: deadline - timedelta(minutes=2)
    page._refresh_countdown()
    assert page._countdown._pulse is not None
    assert page._countdown.graphicsEffect() is not None

    controller.clock = lambda: deadline - timedelta(minutes=45)
    page._refresh_countdown()
    assert page._countdown._pulse is None
    assert page._countdown.graphicsEffect() is None  # and it is left as it was


def test_a_second_tick_does_not_stack_a_second_pulse(window, page) -> None:
    controller = window.controller
    deadline = controller.deadline(page.matchday_id)
    controller.clock = lambda: deadline - timedelta(minutes=1)

    page._refresh_countdown()
    first = page._countdown._pulse
    page._refresh_countdown()

    assert page._countdown._pulse is first


# ---------------------------------------------------------------- results coming in


def test_a_result_updates_that_card_and_leaves_the_others_alone(qtbot, window, page) -> None:
    played, untouched = page.rows[0], page.rows[1]
    type_keys(qtbot, "21")
    cards = list(page.rows)

    window.controller.enter_result(played.match_id, Score(2, 1))

    assert page.rows == cards  # no rebuild: the same widgets
    assert played._status.text() == "zakończony"
    assert played._result.text() == "2:1"
    assert not played.editable
    assert untouched.editable and untouched._status.text() == "zaplanowany"


def test_points_count_up_to_what_the_prediction_was_worth(qtbot, window, page) -> None:
    row = page.rows[0]
    type_keys(qtbot, "21")

    window.controller.enter_result(row.match_id, Score(2, 1))  # exact score, bonuses and all

    qtbot.waitUntil(lambda: row._points_label.text() == "+7", timeout=3000)
    assert row.points == 7  # 5 for the score, 1 for both scoring, 1 for the goals


def test_the_counting_starts_from_zero(qtbot, window, page) -> None:
    row = page.rows[0]

    row.award(7)

    assert row._points_label.text() == "+0"
    qtbot.waitUntil(lambda: row._points_label.text() == "+7", timeout=3000)


def test_points_that_arrive_before_the_result_still_count_up(qtbot, window, page) -> None:
    # A sync announces the points first and the result second; the number must still land.
    row = page.rows[0]
    row.award(5)
    row.update_match(row.match, editable=False)  # the result event arriving afterwards

    assert row._points_label.text() == "+0"  # the refresh must not jump to the final number
    qtbot.waitUntil(lambda: row._points_label.text() == "+5", timeout=3000)


def test_nothing_is_awarded_for_a_zero_score(window, page) -> None:
    row = page.rows[0]

    row.award(0)

    assert row._points_label.text() == "+0" and row._counter is None


def test_a_card_flashes_when_its_result_lands_and_then_calms_down(qtbot, window, page) -> None:
    row = page.rows[0]

    window.controller.enter_result(row.match_id, Score(1, 0))

    assert row._flash > 0
    qtbot.waitUntil(lambda: row._flash == 0, timeout=3000)


def test_a_result_that_arrives_from_a_worker_thread_reaches_the_card(qtbot, window, page) -> None:
    row = page.rows[0]
    worker = threading.Thread(
        target=window.controller.enter_result, args=(row.match_id, Score(3, 0))
    )
    worker.start()
    worker.join()

    qtbot.waitUntil(lambda: row._result.text() == "3:0", timeout=3000)
    assert row._status.text() == "zakończony"


def test_a_postponed_match_shows_it_in_red(window, page) -> None:
    row = page.rows[0]

    window.controller.enter_result(row.match_id, None, MatchStatus.POSTPONED)

    assert row._status.text() == "przełożony"
    assert row._status.property("state") == "void"
    assert row._result.text() == ""


def test_changing_the_rules_changes_what_the_cards_are_worth(window, page) -> None:
    go_to(page, 12)
    before = [row.points for row in page.rows]

    window.controller.save_rules(ScoringRules(exact_score=100))

    after = [row.points for row in page.rows]
    assert after != before
    assert max(after) >= 100  # an exact score is worth what the new rules say


def test_other_rules_do_not_throw_the_player_off_the_matchday(window, page) -> None:
    go_to(page, 12)
    shown = page.matchday_id

    window.controller.save_rules(ScoringRules(exact_score=9))

    assert page.matchday_id == shown


# ------------------------------------------------------------ the league and the game


def test_another_league_means_other_matchdays(window, page) -> None:
    window.controller.set_league("Bundesliga", "2026/27")  # one nothing is stored for

    assert page.matchday_id is None and page.rows == []
    assert not page._empty.isHidden()


def test_new_matches_in_the_matchday_rebuild_the_cards(window, page) -> None:
    from datetime import UTC, datetime

    from typerapp_core.models import Match

    controller = window.controller
    controller.repository.upsert_matches(
        [
            Match(
                matchday_id=page.matchday_id,
                home_team="Leeds",
                away_team="Burnley",
                kickoff=datetime.now(UTC) + timedelta(days=3),
                external_id="late-addition",
            )
        ]
    )

    from typerapp_core.events import MatchesUpdated

    controller.events.publish(MatchesUpdated(matchday_id=page.matchday_id))

    assert len(page.rows) == 6
    assert "Leeds" in [row.match.home_team for row in page.rows]


# ----------------------------------------------------------------------- demo mode


@pytest.fixture
def fast_simulation(monkeypatch):
    monkeypatch.setattr("typerapp_gui.matchday_page.SIMULATION_MS", 30)


def test_the_demo_has_its_own_matchdays_and_the_real_game_comes_back(window, page) -> None:
    real_id = page.matchday_id
    real_cards = len(page.rows)

    window.toggle_demo()
    assert window.demo and page.controller is window.controller
    assert len(page.rows) == 5 and all(row.editable for row in page.rows)

    window.toggle_demo()
    assert page.matchday_id == real_id and len(page.rows) == real_cards


def test_the_play_it_out_button_exists_only_in_the_demo(window, page) -> None:
    assert page._simulate_button.isHidden()
    assert not page._actions["simulate"].isEnabled()

    window.toggle_demo()

    assert not page._simulate_button.isHidden()
    assert page._actions["simulate"].isEnabled()


def test_the_demo_plays_the_matchday_out_match_by_match(
    qtbot, window, page, fast_simulation
) -> None:
    window.toggle_demo()
    before = [(e.player_id, e.points) for e in window.controller.ranking()]

    qtbot.mouseClick(page._simulate_button, Qt.MouseButton.LeftButton)
    assert page.simulating

    qtbot.waitUntil(lambda: all(row.match.is_settled for row in page.rows), timeout=5000)
    qtbot.waitUntil(lambda: not page.simulating, timeout=2000)

    assert [(e.player_id, e.points) for e in window.controller.ranking()] != before
    assert page._simulation_timer is None  # it stopped itself
    assert page._simulate_button.isHidden()  # nothing left to play
    assert "zakończona" in page._hints.text()


def test_a_second_press_does_not_start_a_second_run(qtbot, window, page, monkeypatch) -> None:
    monkeypatch.setattr("typerapp_gui.matchday_page.SIMULATION_MS", 600_000)
    window.toggle_demo()

    page.simulate()
    pending = list(page._simulating)
    page.simulate()

    assert page._simulating == pending and page.simulating


def test_the_simulation_finishes_however_many_ticks_arrive(
    qtbot, window, page, monkeypatch
) -> None:
    # A timer told to fire N times can lose a tick when the loop is busy, and a match stays
    # unplayed. The steps decide when the run is over, not the clock.
    monkeypatch.setattr("typerapp_gui.matchday_page.SIMULATION_MS", 600_000)
    window.toggle_demo()
    page.simulate()

    for _ in range(5):
        assert page.simulating
        page._simulation_step()

    assert not page.simulating and page._simulation_timer is None
    assert window.controller.is_finished(page.matchday_id)


def test_switching_the_demo_off_in_the_middle_stops_the_run(
    qtbot, window, page, monkeypatch
) -> None:
    monkeypatch.setattr("typerapp_gui.matchday_page.SIMULATION_MS", 600_000)
    window.toggle_demo()
    page.simulate()

    window.toggle_demo()

    assert not page.simulating and page._simulation_timer is None
    page._simulation_step()  # a late tick finds nothing to play and breaks nothing


def test_nothing_is_played_outside_the_demo(window, page) -> None:
    page.simulate()

    assert not page.simulating
    assert all(row.match.status is MatchStatus.SCHEDULED for row in page.rows)


def test_closing_the_window_stops_the_page(window, page, qtbot) -> None:
    window.toggle_demo()
    page.simulate()

    window.close()

    assert not page._timer.isActive() and not page.simulating
    assert page._cancels == []


# ----------------------------------------------------------------- the window as a whole


def test_the_keyboard_alone_is_enough_to_fill_in_a_matchday(qtbot, window, page) -> None:
    window.show_page("ranking", animate=False)
    window.show_page("matchday", animate=False)  # away and back: the cursor is still on a card

    type_keys(qtbot, "2100")

    assert len(predictions(window)) == 2


def test_the_page_follows_the_active_game_when_the_demo_toggles_from_a_shortcut(
    qtbot, window, page
) -> None:
    qtbot.keyClick(window, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)

    assert window.demo
    assert page._simulate_button.isHidden() is False


def test_the_league_key_for_the_repository_is_what_resets_the_page() -> None:
    # The page tells a league change from a change of rules by this key, so a rename of it
    # in the core must not go unnoticed here.
    assert ACTIVE_LEAGUE == "active_league"


# ------------------------------------------------------ the keyboard stays on the page


def test_the_keys_still_work_after_walking_into_a_finished_matchday(qtbot, window, page) -> None:
    # The matchday that was left behind took the focused field with it, and a finished one has
    # no field to hand the cursor to; without a place to stay the player was stuck there.
    start = page.matchday_id
    qtbot.keyClick(QApplication.focusWidget(), "[")
    assert window.controller.is_finished(page.matchday_id)

    focus = QApplication.focusWidget()
    assert focus is not None and page.isAncestorOf(focus)

    qtbot.keyClick(focus, "]")
    assert page.matchday_id == start  # and the way back is on the keyboard too


def test_the_cursor_lands_on_the_first_card_of_a_matchday_that_takes_nothing(window, page) -> None:
    go_to(page, 12)

    assert page.focused_row() is page.rows[0]
    assert not page.rows[0].editable  # it is there to walk from, not to type into


def test_a_rebuild_does_not_snatch_the_keyboard_from_somewhere_else(qtbot, window, page) -> None:
    window.show_page("ranking", animate=False)
    button = window._buttons["settings"]
    button.setFocus()

    page.show_matchday(page.matchday_id)  # what a sync does while the player is elsewhere

    assert QApplication.focusWidget() is button
