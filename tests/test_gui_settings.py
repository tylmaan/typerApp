"""The settings page and its dialogs, driven with keys and clicks like a player would."""

from __future__ import annotations

from dataclasses import replace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from typerapp_core.demo import LEAGUE as DEMO_LEAGUE  # noqa: E402
from typerapp_core.events import SettingsChanged  # noqa: E402
from typerapp_core.models import ScoringRules  # noqa: E402
from typerapp_gui.dialogs import Confirm, LeaguePicker, NamePrompt  # noqa: E402
from typerapp_text.settings import SECTIONS, league_options, remove_data_question  # noqa: E402

CLICK = Qt.MouseButton.LeftButton


@pytest.fixture
def page(window, qtbot):
    window.show_page("settings", animate=False)
    page = window.settings_page
    qtbot.waitUntil(page.isVisible, timeout=2000)
    return page


@pytest.fixture
def notices_of():
    """Collect what a page tells the player in the status bar, as it is said."""

    def listen(page) -> list[str]:
        said: list[str] = []
        page._notify = said.append
        return said

    return listen


@pytest.fixture
def notices(window, notices_of):
    return notices_of(window.settings_page)


def focus(qtbot, widget) -> None:
    widget.setFocus()
    qtbot.waitUntil(widget.hasFocus, timeout=2000)


def field(page, key: str):
    return page.rows[key].field


def type_into(qtbot, page, key: str, text: str) -> None:
    target = field(page, key)
    focus(qtbot, target)
    for character in text:
        qtbot.keyClick(target, character)


def rules(window) -> ScoringRules:
    return window.controller.rules()


def answer(qtbot, page, yes: bool = True):
    """Click the dialog that is open the way a player would, and wait for it to go."""
    dialog = page.dialog
    assert dialog is not None
    button = dialog.yes if yes else dialog.no
    qtbot.mouseClick(button, CLICK)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)


# ------------------------------------------------------------------ the numbers


def test_every_setting_is_there_with_its_value(window, page) -> None:
    expected = [setting.key for _, group in SECTIONS for setting in group]

    assert list(page.rows) == expected
    for key, row in page.rows.items():
        assert row.value == getattr(rules(window), key)
        assert row.field.minimum == row.setting.minimum
        assert row.field.maximum == row.setting.maximum


def test_a_digit_sets_the_number_and_saves_it_at_once(window, page, qtbot) -> None:
    type_into(qtbot, page, "exact_score", "8")

    assert rules(window).exact_score == 8
    assert page.rows["exact_score"].value == 8


def test_digits_typed_in_a_row_build_one_number(window, page, qtbot) -> None:
    type_into(qtbot, page, "prediction_deadline_minutes", "60")

    assert rules(window).prediction_deadline_minutes == 60


def test_a_number_that_would_be_too_big_starts_again_from_the_last_digit(
    window, page, qtbot
) -> None:
    type_into(qtbot, page, "prediction_deadline_minutes", "1440")
    assert rules(window).prediction_deadline_minutes == 1440

    qtbot.keyClick(field(page, "prediction_deadline_minutes"), "5")  # 14405 is over the limit

    assert rules(window).prediction_deadline_minutes == 5


def test_leaving_the_field_ends_the_number_being_typed(window, page, qtbot) -> None:
    type_into(qtbot, page, "exact_score", "1")
    focus(qtbot, field(page, "goal_difference"))  # the cursor leaves, and does not come back

    qtbot.keyClick(field(page, "exact_score"), "2")

    assert rules(window).exact_score == 2  # not 12


def test_backspace_takes_the_last_digit_away(window, page, qtbot) -> None:
    type_into(qtbot, page, "prediction_deadline_minutes", "45")

    qtbot.keyClick(field(page, "prediction_deadline_minutes"), Qt.Key.Key_Backspace)

    assert rules(window).prediction_deadline_minutes == 4


@pytest.mark.parametrize(
    ("key", "step"),
    [("+", 1), ("=", 1), (Qt.Key.Key_Right, 1), ("-", -1), (Qt.Key.Key_Left, -1)],
)
def test_plus_minus_and_the_side_arrows_change_it_by_one(window, page, qtbot, key, step) -> None:
    focus(qtbot, field(page, "exact_score"))
    start = rules(window).exact_score

    qtbot.keyClick(field(page, "exact_score"), key)

    assert rules(window).exact_score == start + step


def test_the_buttons_beside_the_number_change_it_too(window, page, qtbot) -> None:
    target = field(page, "exact_score")
    start = rules(window).exact_score

    qtbot.mouseClick(target._more, CLICK)
    qtbot.mouseClick(target._more, CLICK)
    qtbot.mouseClick(target._less, CLICK)

    assert rules(window).exact_score == start + 1


def test_the_wheel_changes_it(window, page, qtbot) -> None:
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent

    target = field(page, "exact_score")
    start = rules(window).exact_score
    event = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )

    QApplication.sendEvent(target, event)

    assert rules(window).exact_score == start + 1


def test_a_number_stops_at_its_limits_and_says_nothing(window, page, qtbot) -> None:
    saved: list[object] = []
    window.session.events.subscribe(SettingsChanged, saved.append)
    type_into(qtbot, page, "joker_multiplier", "1")
    saved.clear()

    qtbot.keyClick(field(page, "joker_multiplier"), "-")  # the lowest multiplier is 1

    assert rules(window).joker_multiplier == 1
    assert saved == []
    assert not field(page, "joker_multiplier")._less.isEnabled()


def test_a_number_that_is_zero_switches_a_reward_off(window, page, qtbot) -> None:
    type_into(qtbot, page, "total_goals", "0")

    assert rules(window).total_goals == 0


def test_the_new_rules_change_the_ranking(window, page, qtbot) -> None:
    before = [e.points for e in window.controller.ranking()]

    type_into(qtbot, page, "exact_score", "9")

    assert [e.points for e in window.controller.ranking()] != before


def test_rules_changed_elsewhere_show_up_without_being_saved_again(window, page) -> None:
    saved: list[object] = []
    window.session.events.subscribe(SettingsChanged, saved.append)

    window.controller.save_rules(replace(rules(window), exact_score=12, total_goals=3))

    assert page.rows["exact_score"].value == 12
    assert page.rows["total_goals"].value == 3
    assert len(saved) == 1  # showing it did not save it again


def test_a_value_the_rules_refuse_is_taken_back(window, page, qtbot, notices, monkeypatch) -> None:
    def refuse(_rules):
        raise ValueError("zła wartość")

    monkeypatch.setattr(window.controller, "save_rules", refuse)

    before = rules(window).exact_score
    type_into(qtbot, page, "exact_score", "7")  # the number shows 7 until the rules say no

    assert notices == ["Nieprawidłowa wartość: zła wartość"]
    assert page.rows["exact_score"].value == before == rules(window).exact_score


# ----------------------------------------------------------------- the keyboard


def test_the_cursor_starts_on_the_first_number(window, page, qtbot) -> None:
    first = field(page, "exact_score")

    qtbot.waitUntil(first.hasFocus, timeout=2000)


def test_up_and_down_move_between_the_numbers(window, page, qtbot) -> None:
    keys = list(page.rows)
    focus(qtbot, field(page, keys[0]))

    qtbot.keyClick(field(page, keys[0]), Qt.Key.Key_Down)
    qtbot.waitUntil(field(page, keys[1]).hasFocus, timeout=2000)
    qtbot.keyClick(field(page, keys[1]), Qt.Key.Key_Up)
    qtbot.waitUntil(field(page, keys[0]).hasFocus, timeout=2000)
    qtbot.keyClick(field(page, keys[0]), Qt.Key.Key_Up)  # nothing above the first one
    assert field(page, keys[0]).hasFocus()


def test_down_from_the_last_number_goes_to_the_players_and_up_comes_back(
    window, page, qtbot
) -> None:
    last = field(page, list(page.rows)[-1])
    focus(qtbot, last)

    qtbot.keyClick(last, Qt.Key.Key_Down)
    qtbot.waitUntil(page.players.hasFocus, timeout=2000)
    assert page.players.currentRow() == 0

    qtbot.keyClick(page.players, Qt.Key.Key_Up)
    qtbot.waitUntil(last.hasFocus, timeout=2000)


def test_clicking_a_label_puts_the_cursor_in_its_number(window, page, qtbot) -> None:
    row = page.rows["total_goals"]

    qtbot.mouseClick(row, CLICK, pos=row.rect().topLeft() + row.rect().center() / 4)

    qtbot.waitUntil(row.field.hasFocus, timeout=2000)


def test_ctrl_shortcuts_of_the_window_still_work_in_a_number(window, page, qtbot) -> None:
    focus(qtbot, field(page, "exact_score"))

    qtbot.keyClick(field(page, "exact_score"), "1", Qt.KeyboardModifier.ControlModifier)

    assert window.current_page == "matchday"


# ---------------------------------------------------------------------- players


def test_the_players_are_listed_with_a_mark_on_the_one_at_the_keyboard(window, page) -> None:
    names = [player.name for player in window.controller.players()]

    assert page.players.names == names
    assert page.players.item(names.index("Kuba")).text().startswith("▸")


def test_the_mark_moves_with_the_keyboard(window, page) -> None:
    window.switch_player(1)

    active = window.controller.active_player().name
    marked = [i for i in range(page.players.count()) if page.players.item(i).text().startswith("▸")]
    assert [page.players.names[i] for i in marked] == [active]


def test_adding_a_player_asks_for_a_name(window, page, qtbot) -> None:
    page.add_player()

    assert isinstance(page.dialog, NamePrompt)
    qtbot.waitUntil(page.dialog.edit.hasFocus, timeout=2000)


def test_a_new_player_is_added_and_listed(window, page, qtbot, notices) -> None:
    page.add_player()
    page.dialog.edit.setText("  Ewa ")

    qtbot.mouseClick(page.dialog.add, CLICK)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert "Ewa" in [player.name for player in window.controller.players()]
    assert "Ewa" in page.players.names
    assert notices == ["Dodano gracza Ewa"]


def test_enter_in_the_name_adds_the_player(window, page, qtbot) -> None:
    page.add_player()
    page.dialog.edit.setText("Ewa")

    qtbot.keyClick(page.dialog.edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert "Ewa" in page.players.names


def test_an_empty_name_adds_nobody(window, page, qtbot, notices) -> None:
    before = page.players.names
    page.add_player()

    with qtbot.waitSignal(page.dialog.rejected, timeout=2000):  # a name is needed to say yes
        qtbot.mouseClick(page.dialog.add, CLICK)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert page.players.names == before
    assert notices == []


def test_a_name_that_is_taken_is_refused_whatever_its_case(window, page, qtbot, notices) -> None:
    page.add_player()
    page.dialog.edit.setText("kuba")

    qtbot.mouseClick(page.dialog.add, CLICK)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert notices == ["Taki gracz już istnieje"]
    assert len(window.controller.players()) == 5


def test_a_player_is_deleted_only_after_the_player_says_yes(window, page, qtbot, notices) -> None:
    page.players.setCurrentRow(page.players.names.index("Darek"))

    page.delete_player()
    assert isinstance(page.dialog, Confirm)
    assert "Darek" in page.dialog.heading.text()
    answer(qtbot, page, yes=False)
    assert "Darek" in page.players.names

    page.delete_player()
    answer(qtbot, page, yes=True)

    assert "Darek" not in page.players.names
    assert "Darek" not in [p.name for p in window.controller.players()]
    assert notices == ["Gracz usunięty"]


def test_the_cursor_of_a_question_starts_on_no(window, page, qtbot) -> None:
    page.players.setCurrentRow(0)
    page.delete_player()

    qtbot.waitUntil(page.dialog.no.hasFocus, timeout=2000)
    assert page.dialog.no.isDefault()


def test_escape_cancels_a_question(window, page, qtbot) -> None:
    page.players.setCurrentRow(0)
    page.delete_player()
    qtbot.waitUntil(page.dialog.no.hasFocus, timeout=2000)

    qtbot.keyClick(page.dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert len(window.controller.players()) == 5


def test_nobody_is_deleted_without_choosing_somebody(window, page, notices) -> None:
    page.players.clearSelection()
    page.players.setCurrentRow(-1)

    page.delete_player()

    assert page.dialog is None
    assert notices == ["Wybierz gracza na liście"]


def test_deleting_the_player_at_the_keyboard_hands_the_seat_over(window, page, qtbot) -> None:
    page.players.setCurrentRow(page.players.names.index("Kuba"))

    page.delete_player()
    answer(qtbot, page)

    assert window.controller.active_player().name != "Kuba"
    marked = [t for t in (page.players.item(i).text() for i in range(4)) if t.startswith("▸")]
    assert len(marked) == 1


def test_the_letters_of_the_terminal_version_open_the_same_dialogs(window, page, qtbot) -> None:
    focus(qtbot, field(page, "exact_score"))

    qtbot.keyClick(field(page, "exact_score"), "a")
    assert isinstance(page.dialog, NamePrompt)
    qtbot.keyClick(page.dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    qtbot.keyClick(field(page, "exact_score"), "r")
    assert isinstance(page.dialog, Confirm)
    qtbot.keyClick(page.dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    qtbot.keyClick(field(page, "exact_score"), "l")
    assert isinstance(page.dialog, LeaguePicker)
    qtbot.keyClick(page.dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert rules(window).exact_score == ScoringRules().exact_score  # letters typed no number


def test_only_one_dialog_is_open_at_a_time(window, page, qtbot) -> None:
    page.add_player()
    first = page.dialog

    page.restore_defaults()

    assert isinstance(page.dialog, Confirm)
    assert page.dialog is not first
    assert not first.isVisible()


# ----------------------------------------------------------------- the defaults


def test_the_defaults_come_back_after_a_yes(window, page, qtbot, notices) -> None:
    type_into(qtbot, page, "exact_score", "9")
    type_into(qtbot, page, "prediction_deadline_minutes", "30")

    page.restore_defaults()
    answer(qtbot, page)

    assert rules(window) == ScoringRules()
    assert all(row.value == getattr(ScoringRules(), key) for key, row in page.rows.items())
    assert notices == ["Przywrócono domyślne zasady"]


def test_the_defaults_stay_away_after_a_no(window, page, qtbot) -> None:
    type_into(qtbot, page, "exact_score", "9")

    page.restore_defaults()
    answer(qtbot, page, yes=False)

    assert rules(window).exact_score == 9


# ------------------------------------------------------------------ league and data


def test_the_source_says_where_the_results_come_from(window, page) -> None:
    assert (
        page._source.text()
        == f"Liga: {DEMO_LEAGUE} {window.controller.league()[1]} · źródło: ręcznie wpisywane"
    )
    assert page._last_sync.text() == "jeszcze nie pobierano"


def test_the_league_picker_lists_the_competitions_and_marks_the_current_one(
    window, page, qtbot
) -> None:
    page.pick_league()

    picker = page.dialog
    assert isinstance(picker, LeaguePicker)
    options = league_options(window.controller)
    assert picker.list.count() == len(options)
    assert picker.chosen == options[0]


def test_a_league_picked_becomes_the_league_of_the_game(window, page, qtbot, notices) -> None:
    page.pick_league()
    page.dialog.list.setCurrentRow(2)
    wanted = page.dialog.chosen

    qtbot.keyClick(page.dialog.list, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert window.controller.league() == (wanted.league, wanted.season)
    assert notices == [f"Liga: {wanted.league}"]
    assert wanted.league in page._source.text()
    assert wanted.league in window._league.text()


def test_a_league_that_can_be_fetched_is_fetched_once_picked(
    window, page, qtbot, monkeypatch
) -> None:
    calls: list[int] = []
    page._after_league_pick = lambda: calls.append(1)
    monkeypatch.setattr(window.controller, "can_sync", lambda: True)

    page.pick_league()
    page.dialog.accept()
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert calls == [1]


def test_a_league_without_a_source_is_not_fetched(window, page, qtbot) -> None:
    calls: list[int] = []
    page._after_league_pick = lambda: calls.append(1)

    page.pick_league()
    page.dialog.accept()
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert calls == []


def test_cancelling_the_league_picker_changes_nothing(window, page, qtbot) -> None:
    before = window.controller.league()
    page.pick_league()
    page.dialog.list.setCurrentRow(3)

    qtbot.keyClick(page.dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)

    assert window.controller.league() == before


def test_the_data_of_a_league_is_removed_after_a_yes(window, page, qtbot, notices) -> None:
    league = window.controller.league()

    page.remove_league_data()
    assert isinstance(page.dialog, Confirm)
    assert page.dialog.heading.text() == remove_data_question(*league)
    answer(qtbot, page)

    assert window.controller.matchdays() == []
    assert "Darek" not in [p.name for p in window.controller.players()]
    assert notices[-1].startswith("Usunięto kolejki demo")


def test_the_data_of_a_league_stays_after_a_no(window, page, qtbot) -> None:
    page.remove_league_data()
    answer(qtbot, page, yes=False)

    assert len(window.controller.matchdays()) == 2


def test_with_no_league_there_is_no_data_to_remove(empty_window, notices_of) -> None:
    page = empty_window.settings_page
    said = notices_of(page)

    page.remove_league_data()

    assert page.dialog is None
    assert said == ["Najpierw wybierz ligę"]
    assert page._source.text().startswith("Liga: nie wybrano ligi")


# ------------------------------------------------------------------- the demo


def test_the_demo_has_no_league_to_pick_and_no_data_to_remove(window, page, qtbot) -> None:
    window.toggle_demo()

    assert not page._league_button.isVisible()
    assert not page._remove_button.isVisible()
    assert page._source.text() == "Tryb demo"
    assert "D usuń" not in page._hints.text() and "L liga" not in page._hints.text()

    page.pick_league()
    page.remove_league_data()
    assert page.dialog is None

    focus(qtbot, field(page, "exact_score"))
    qtbot.keyClick(field(page, "exact_score"), "l")  # the keys are off as well as the buttons
    qtbot.keyClick(field(page, "exact_score"), "d")
    assert page.dialog is None


def test_the_demo_keeps_its_own_players_and_rules(window, page, qtbot) -> None:
    window.toggle_demo()
    type_into(qtbot, page, "exact_score", "9")

    assert window.controller.rules().exact_score == 9
    window.toggle_demo()
    assert page.rows["exact_score"].value == 5  # the real game was not touched


def test_leaving_the_demo_brings_back_the_league_buttons(window, page) -> None:
    window.toggle_demo()
    window.toggle_demo()

    assert page._league_button.isVisible() and page._remove_button.isVisible()
    assert "D usuń dane ligi" in page._hints.text()


def test_the_page_stops_listening_when_the_window_closes(window, page) -> None:
    window.close()

    assert page._cancels == []
