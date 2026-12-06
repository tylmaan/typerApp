"""The ranking and the profile, driven the way a player drives them: with keys and clicks.

The seeded game has five players and two matchdays, one of them still open, so a result entered
into it moves people on the table.
"""

from __future__ import annotations

import threading

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from typerapp_core.controller import TyperController  # noqa: E402
from typerapp_core.events import EventBus  # noqa: E402
from typerapp_core.models import MatchStatus, Score  # noqa: E402
from typerapp_core.repository import Repository  # noqa: E402
from typerapp_gui import ranking_page  # noqa: E402
from typerapp_gui.widgets import ranking_board  # noqa: E402
from typerapp_gui.window import TyperWindow  # noqa: E402

SCORES = (Score(2, 1), Score(0, 0), Score(1, 0), Score(0, 3), Score(3, 3), Score(4, 1))


def order(controller: TyperController, matchday_id: int | None = None) -> list[int]:
    return [entry.player_id for entry in controller.ranking(matchday_id)]


def settle_something(controller: TyperController) -> None:
    """Enter results until the overall table changes, which a seeded game always does."""
    before = order(controller)
    matchday = controller.current_matchday()
    assert matchday is not None
    for match in controller.matches(matchday.id):
        if match.status is not MatchStatus.SCHEDULED:
            continue
        for score in SCORES:
            controller.enter_result(match.id, score)
            if order(controller) != before:
                return
    pytest.fail("no result changed the table")


def go_to(window: TyperWindow, qtbot, key: str):
    window.show_page(key, animate=False)
    page = window.ranking_page if key == "ranking" else window.profile_page
    qtbot.waitUntil(page.isVisible, timeout=2000)
    return page


@pytest.fixture
def page(window, qtbot):
    return go_to(window, qtbot, "ranking")


def positions(page) -> list[int]:
    """The players as they stand on the board, top to bottom."""
    return [
        row.player_id for row in sorted(page.board.rows.values(), key=lambda row: row.pos().y())
    ]


def settled(page, qtbot) -> None:
    qtbot.waitUntil(lambda: not page.board.sliding, timeout=3000)


# ------------------------------------------------------------------- the table


def test_the_ranking_shows_a_card_for_every_player_in_order(window, page) -> None:
    controller = window.controller

    assert [row.player_id for row in page.rows] == order(controller)
    assert [row.entry.position for row in page.rows] == [1, 2, 3, 4, 5]
    assert page._title.text() == "Ranking ogólny"
    assert page._position.text() == f"1/{1 + len(controller.matchdays())}"


def test_every_card_sits_in_its_own_slot(window, page) -> None:
    for index, row in enumerate(page.rows):
        assert row.pos() == page.board.slot(index)
        assert row.width() == page.board.width()


def test_the_leader_is_marked_and_so_is_the_player_at_the_keyboard(window, page) -> None:
    mine = window.controller.active_player()

    marked = [row for row in page.rows if row.is_me]

    assert [row.player_id for row in marked] == [mine.id]
    assert page.rows[0]._position.property("leader") is True
    assert page.rows[1]._position.property("leader") is False


def test_the_mark_follows_the_keyboard_to_the_next_player(window, page) -> None:
    window.switch_player(1)

    marked = [row for row in page.rows if row.is_me]
    assert [row.player_id for row in marked] == [window.controller.active_player().id]


def test_the_cursor_starts_on_the_player_at_the_keyboard(window, page, qtbot) -> None:
    mine = window.controller.active_player()

    qtbot.waitUntil(lambda: page.focused_row() is not None, timeout=2000)

    assert page.focused_row().player_id == mine.id


# ------------------------------------------------------------- results arriving


def test_a_result_moves_the_cards_instead_of_drawing_them_again(window, page, qtbot) -> None:
    cards = dict(page.board.rows)

    settle_something(window.controller)

    assert page.board.rows == cards  # the same widgets, in new places
    assert [row.player_id for row in page.rows] == order(window.controller)


def test_the_cards_slide_to_their_new_places(window, page, qtbot) -> None:
    before = positions(page)

    settle_something(window.controller)

    assert page.board.sliding
    settled(page, qtbot)
    assert positions(page) == order(window.controller) != before
    for index, row in enumerate(page.rows):
        assert row.pos() == page.board.slot(index)


def test_a_card_is_somewhere_between_while_it_slides(window, page, qtbot, monkeypatch) -> None:
    monkeypatch.setattr(ranking_board, "SLIDE_MS", 600)
    moved = None
    before = {row.player_id: row.pos().y() for row in page.rows}

    settle_something(window.controller)
    qtbot.wait(250)

    for row in page.rows:
        target = page.board.slot(page.board.order.index(row.player_id)).y()
        if before[row.player_id] != target:
            moved = row
            break
    assert moved is not None
    low, high = sorted((before[moved.player_id], target))
    assert low < moved.pos().y() < high
    settled(page, qtbot)


def test_who_moved_is_told_with_an_arrow(window, page, qtbot) -> None:
    before = {row.player_id: row.entry.position for row in page.rows}

    settle_something(window.controller)

    for row in page.rows:
        gained = before[row.player_id] - row.entry.position
        if gained > 0:
            assert row.movement_text == f"▲{gained}"
            assert row._movement.property("state") == "up"
        elif gained < 0:
            assert row.movement_text == f"▼{-gained}"
            assert row._movement.property("state") == "down"
        else:
            assert row.movement_text == "—"
    settled(page, qtbot)


def test_the_points_count_up_to_the_new_total(window, page, qtbot) -> None:
    before = {row.player_id: row.entry.points for row in page.rows}

    settle_something(window.controller)

    row = next(row for row in page.rows if row.entry.points != before[row.player_id])
    assert row.counting
    assert row.points_text == f"{before[row.player_id]} pkt"  # still the old number at the start
    qtbot.waitUntil(lambda: row.points_text == f"{row.entry.points} pkt", timeout=3000)
    assert not row.counting


def test_a_new_total_while_counting_starts_from_where_the_card_is(window, page) -> None:
    row = page.rows[0]
    entry = row.entry

    row.update_entry(_with_points(entry, entry.points + 5), animate=True)
    row.update_entry(_with_points(entry, entry.points + 9), animate=True)

    assert row.counting
    assert row.entry.points == entry.points + 9


def test_a_result_from_a_worker_thread_reaches_the_cards(window, page, qtbot) -> None:
    before = order(window.controller)

    worker = threading.Thread(target=settle_something, args=(window.controller,))
    worker.start()
    worker.join()

    qtbot.waitUntil(lambda: positions(page) == order(window.controller), timeout=3000)
    assert positions(page) != before


def test_new_rules_change_the_numbers_on_the_cards(window, page, qtbot) -> None:
    from dataclasses import replace

    rules = window.controller.rules()
    window.controller.save_rules(replace(rules, exact_score=rules.exact_score + 20))

    qtbot.waitUntil(
        lambda: (
            [row.entry.points for row in page.rows]
            == [e.points for e in window.controller.ranking()]
        ),
        timeout=3000,
    )
    assert page.rows[0].entry.points == window.controller.ranking()[0].points


# ------------------------------------------------------- since the player last looked


def test_movement_that_happened_out_of_sight_is_played_when_the_page_opens(
    window, qtbot, monkeypatch
) -> None:
    monkeypatch.setattr(ranking_page, "SLIDE_DELAY_MS", 100)
    ranking = window.ranking_page
    old = order(window.controller)
    window.show_page("matchday", animate=False)

    settle_something(window.controller)

    assert not ranking.board.sliding  # nobody is watching
    assert positions(ranking) == old  # the cards are where the player last saw them
    assert any(row.movement_text != "—" for row in ranking.rows)

    window.show_page("ranking", animate=False)
    now = order(window.controller)
    for row in ranking.rows:  # the arrows say how far each one went since the player looked
        gained = old.index(row.player_id) - now.index(row.player_id)
        assert row.entry.position - 1 == now.index(row.player_id)
        assert row.delta == gained
    assert any(row.delta for row in ranking.rows)
    qtbot.waitUntil(lambda: ranking.board.sliding, timeout=2000)
    settled(ranking, qtbot)
    assert positions(ranking) == now


def test_the_arrows_go_away_once_the_player_has_seen_them(window, qtbot, monkeypatch) -> None:
    monkeypatch.setattr(ranking_page, "SLIDE_DELAY_MS", 50)
    ranking = window.ranking_page
    window.show_page("matchday", animate=False)
    settle_something(window.controller)
    window.show_page("ranking", animate=False)
    qtbot.waitUntil(lambda: ranking.board.sliding, timeout=2000)
    settled(ranking, qtbot)

    window.show_page("matchday", animate=False)
    window.show_page("ranking", animate=False)

    assert all(row.movement_text == "—" for row in ranking.rows)


# ---------------------------------------------------------------- the other tables


def test_the_arrows_of_the_title_walk_through_the_tables(window, page) -> None:
    total = 1 + len(window.controller.matchdays())

    page._next.click()
    assert page._title.text().startswith("Ranking kolejki")
    assert page._position.text() == f"2/{total}"
    assert [row.player_id for row in page.rows] == order(window.controller, page.scope_id)

    page._previous.click()
    assert page._title.text() == "Ranking ogólny"


def test_the_keys_walk_through_the_tables_and_wrap_around(window, page, qtbot) -> None:
    total = 1 + len(window.controller.matchdays())
    row = page.focused_row()

    qtbot.keyClick(row, "]")
    assert page._position.text() == f"2/{total}"
    qtbot.keyClick(page.focused_row(), "[")
    assert page._position.text() == f"1/{total}"
    qtbot.keyClick(page.focused_row(), "[")  # before the first one is the last one
    assert page._position.text() == f"{total}/{total}"


def test_left_and_right_on_a_card_change_the_table_too(window, page, qtbot) -> None:
    qtbot.keyClick(page.focused_row(), Qt.Key.Key_Right)
    assert page.scope_id is not None

    qtbot.keyClick(page.focused_row(), Qt.Key.Key_Left)
    assert page.scope_id is None


def test_the_cards_regroup_when_the_table_changes(window, page, qtbot) -> None:
    cards = dict(page.board.rows)

    page.switch_scope(1)
    settled(page, qtbot)

    assert page.board.rows == cards
    assert positions(page) == order(window.controller, page.scope_id)


def test_a_matchday_table_counts_only_that_matchday(window, page) -> None:
    page.switch_scope(1)

    expected = {e.player_id: e.points for e in window.controller.ranking(page.scope_id)}
    assert {row.player_id: row.entry.points for row in page.rows} == expected


def test_with_only_one_table_there_is_nothing_to_walk_to(window, page, monkeypatch) -> None:
    notices: list[str] = []
    page._notify = notices.append
    monkeypatch.setattr(window.controller, "matchdays", lambda: [])
    page.reset()

    page.switch_scope(1)

    assert page.scope_id is None
    assert notices == ["Tabel kolejek jeszcze nie ma"]
    assert not page._next.isEnabled()


# ------------------------------------------------------------------ the keyboard


def test_the_arrows_move_between_the_cards_and_stop_at_the_ends(window, page, qtbot) -> None:
    qtbot.waitUntil(lambda: page.focused_row() is not None, timeout=2000)
    first, last = page.rows[0], page.rows[-1]

    for _ in range(10):
        qtbot.keyClick(page.focused_row(), Qt.Key.Key_Up)
    qtbot.waitUntil(first.hasFocus, timeout=2000)

    for _ in range(10):
        qtbot.keyClick(page.focused_row(), Qt.Key.Key_Down)
    qtbot.waitUntil(last.hasFocus, timeout=2000)


def test_enter_opens_the_profile_of_the_player_under_the_cursor(window, page, qtbot) -> None:
    row = page.rows[2]
    row.setFocus()
    qtbot.waitUntil(row.hasFocus, timeout=2000)

    qtbot.keyClick(row, Qt.Key.Key_Return)

    assert window.current_page == "profile"
    assert window.profile_page.player_id == row.player_id


def test_a_double_click_opens_the_profile_too(window, page, qtbot) -> None:
    row = page.rows[1]

    qtbot.mouseDClick(row, Qt.MouseButton.LeftButton)

    assert window.current_page == "profile"
    assert window.profile_page.player_id == row.player_id


def test_a_single_click_only_puts_the_cursor_there(window, page, qtbot) -> None:
    row = page.rows[3]

    qtbot.mouseClick(row, Qt.MouseButton.LeftButton)

    qtbot.waitUntil(row.hasFocus, timeout=2000)
    assert window.current_page == "ranking"


# ------------------------------------------------------- players and games coming and going


def test_a_player_added_in_the_settings_is_there_when_the_page_opens(window, qtbot) -> None:
    window.controller.add_player("Ewa")

    page = go_to(window, qtbot, "ranking")

    assert "Ewa" in [row.entry.player_name for row in page.rows]
    assert len(page.rows) == 6
    assert (
        page.board.height()
        == 6 * (ranking_board.ROW_HEIGHT + ranking_board.GAP) - ranking_board.GAP
    )


def test_a_deleted_player_leaves_the_table(window, page, qtbot) -> None:
    gone = page.rows[-1]
    gone_id = gone.player_id

    window.controller.delete_player(gone_id)

    assert gone_id not in page.board.rows
    assert len(page.rows) == 4
    settled(page, qtbot)
    assert positions(page) == order(window.controller)


def test_the_demo_has_its_own_table_and_starts_without_movement(window, page, qtbot) -> None:
    window.toggle_demo()

    assert [row.player_id for row in page.rows] == order(window.controller)
    assert all(row.movement_text == "—" for row in page.rows)

    window.toggle_demo()
    assert [row.player_id for row in page.rows] == order(window.controller)


def test_the_page_is_empty_when_there_are_no_players(empty_window, qtbot) -> None:
    page = go_to(empty_window, qtbot, "ranking")

    assert page.rows == []
    assert page._empty.isVisible() and not page._scroll.isVisible()


def test_leaving_the_window_stops_the_page_listening(window, page) -> None:
    window.close()

    assert page._cancels == []


# --------------------------------------------------------------------- the profile


@pytest.fixture
def profile(window, qtbot):
    return go_to(window, qtbot, "profile")


def test_the_profile_shows_the_figures_of_the_player_at_the_keyboard(window, profile) -> None:
    controller = window.controller
    mine = controller.active_player()
    stats = controller.player_stats(mine.id)

    assert profile._name.text() == mine.name
    assert profile.tile("points").value == str(stats.entry.points)
    assert profile.tile("position").value == f"{stats.entry.position}."
    assert profile.tile("accuracy").value == f"{stats.accuracy}%"
    assert profile.tile("jokers").value == f"{stats.jokers_hit} z {stats.jokers_played}"
    assert profile.tile("exact").value == str(stats.entry.exact_hits)
    assert profile.tile("difference").value == str(stats.entry.difference_hits)
    assert profile.tile("outcome").value == str(stats.entry.outcome_hits)
    assert profile.tile("misses").value == str(stats.misses)
    assert profile._whose.text() == "Gracz przy klawiaturze"


def test_a_line_for_every_matchday(window, profile) -> None:
    stats = window.controller.player_stats(window.controller.active_player().id)

    assert [line.matchday_id for line in profile.lines] == [r.matchday.id for r in stats.matchdays]
    assert profile.lines[0]._number.text() == f"Kolejka {stats.matchdays[0].matchday.number}"


def test_a_matchday_without_predictions_says_so(window, profile) -> None:
    kuba = window.controller.active_player()  # the seeded player with an empty open matchday
    open_line = profile.lines[-1]

    assert kuba.name == "Kuba"
    assert open_line.points_text == "—"
    assert open_line.state_text.startswith("bez typów")


def test_the_profile_follows_the_player_when_the_keyboard_changes_hands(window, profile) -> None:
    window.switch_player(1)

    assert profile.player_id == window.controller.active_player().id
    assert profile._name.text() == window.controller.active_player().name


def test_the_ranking_can_send_the_profile_to_somebody_else(window, qtbot) -> None:
    ranking = go_to(window, qtbot, "ranking")
    other = next(row for row in ranking.rows if not row.is_me)

    window.open_profile(other.player_id)

    profile = window.profile_page
    assert window.current_page == "profile"
    assert profile._name.text() == other.entry.player_name
    assert not profile.is_own
    assert "Ctrl" in profile._whose.text()


def test_the_keyboard_changing_hands_brings_the_profile_back(window, qtbot) -> None:
    ranking = go_to(window, qtbot, "ranking")
    other = next(row for row in ranking.rows if not row.is_me)
    window.open_profile(other.player_id)

    window.switch_player(1)

    assert window.profile_page.player_id == window.controller.active_player().id
    assert window.profile_page.is_own


def test_looking_at_your_own_card_in_the_ranking_is_just_your_profile(window, qtbot) -> None:
    ranking = go_to(window, qtbot, "ranking")
    mine = next(row for row in ranking.rows if row.is_me)

    window.open_profile(mine.player_id)

    assert window.profile_page.is_own


def player_who_scores(window) -> int:
    """Who gets points from the result :func:`settle_something` enters, found on a copy."""
    from typerapp_core.demo import seed_demo_data

    with Repository() as repo:
        seed_demo_data(repo)
        copy = TyperController(repo, EventBus())
        before = {e.player_id: e.points for e in copy.ranking()}
        settle_something(copy)
        changed = [e.player_name for e in copy.ranking() if e.points != before[e.player_id]]
    return next(p.id for p in window.controller.players() if p.name == changed[0])


def test_a_result_updates_the_profile_in_place(window, profile, qtbot) -> None:
    player = player_who_scores(window)
    profile.show_player(player)
    lines = dict(profile._lines)
    before = profile.tile("points").value

    settle_something(window.controller)

    after = window.controller.player_stats(player).entry.points
    assert profile._lines == lines  # the same widgets
    assert profile.tile("points").value == str(after) != before
    assert profile.lines[-1].points_text == f"{profile.lines[-1].row.points} pkt"


def test_the_arrows_move_between_the_matchdays(window, profile, qtbot) -> None:
    first, last = profile.lines[0], profile.lines[-1]
    first.setFocus()
    qtbot.waitUntil(first.hasFocus, timeout=2000)

    qtbot.keyClick(first, Qt.Key.Key_Down)
    qtbot.waitUntil(last.hasFocus, timeout=2000)
    qtbot.keyClick(last, Qt.Key.Key_Down)  # stops at the end
    qtbot.keyClick(last, Qt.Key.Key_Up)
    qtbot.waitUntil(first.hasFocus, timeout=2000)


def test_enter_on_a_matchday_opens_it_on_the_matchday_page(window, profile, qtbot) -> None:
    line = profile.lines[0]
    line.setFocus()
    qtbot.waitUntil(line.hasFocus, timeout=2000)

    qtbot.keyClick(line, Qt.Key.Key_Return)

    assert window.current_page == "matchday"
    assert window.matchday_page.matchday_id == line.matchday_id
    assert window.matchday_page.is_own


def test_a_matchday_of_another_player_opens_read_only(window, qtbot) -> None:
    ranking = go_to(window, qtbot, "ranking")
    other = next(row for row in ranking.rows if not row.is_me)
    window.open_profile(other.player_id)
    line = window.profile_page.lines[0]

    qtbot.mouseDClick(line, Qt.MouseButton.LeftButton)

    assert window.current_page == "matchday"
    assert window.matchday_page.matchday_id == line.matchday_id
    assert window.matchday_page.player_id == other.player_id
    assert not window.matchday_page.is_own
    assert all(not row.editable for row in window.matchday_page.rows)


def test_coming_back_to_the_profile_puts_the_cursor_on_the_matchday_last_opened(
    window, profile, qtbot
) -> None:
    line = profile.lines[-1]
    line.setFocus()
    qtbot.waitUntil(line.hasFocus, timeout=2000)
    qtbot.keyClick(line, Qt.Key.Key_Return)

    window.show_page("profile", animate=False)

    qtbot.waitUntil(line.hasFocus, timeout=2000)


def test_the_profile_is_empty_when_there_are_no_players(empty_window, qtbot) -> None:
    page = go_to(empty_window, qtbot, "profile")

    assert page._empty.isVisible() and not page._body.isVisible()
    assert page.lines == []


def test_the_keyboard_stays_on_the_page_after_a_rebuild(window, profile, qtbot) -> None:
    profile.lines[0].setFocus()
    qtbot.waitUntil(profile.lines[0].hasFocus, timeout=2000)

    window.toggle_demo()  # another game, another matchdays: the lines are built again

    qtbot.waitUntil(lambda: QApplication.focusWidget() is not None, timeout=2000)
    assert profile.isAncestorOf(QApplication.focusWidget())


def _with_points(entry, points):
    from dataclasses import replace

    return replace(entry, points=points)
