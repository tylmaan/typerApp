"""The hand-typed result, the card menu, the notices, the cheat sheet and the icon."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QContextMenuEvent, QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from typerapp_core.models import MatchStatus, Score  # noqa: E402
from typerapp_gui import toast  # noqa: E402
from typerapp_gui.dialogs import ResultDialog  # noqa: E402
from typerapp_gui.help_dialog import GENERAL, PAGES, HelpDialog  # noqa: E402
from typerapp_gui.icon import SIZES, app_icon  # noqa: E402
from typerapp_gui.theme import PALETTE  # noqa: E402
from typerapp_gui.window import PAGES as WINDOW_PAGES  # noqa: E402

CLICK = Qt.MouseButton.LeftButton


@pytest.fixture
def page(window, qtbot):
    page = window.matchday_page
    qtbot.waitUntil(lambda: page.focused_row() is not None, timeout=2000)
    return page


def finish_dialog(qtbot, page) -> None:
    qtbot.waitUntil(lambda: page.dialog is None, timeout=2000)


def focus(qtbot, widget) -> None:
    widget.setFocus()
    qtbot.waitUntil(widget.hasFocus, timeout=2000)


def type_result(qtbot, dialog, digits: str) -> None:
    for digit in digits:
        qtbot.keyClick(QApplication.focusWidget(), digit)


# --------------------------------------------------------------- the typed result


def test_w_opens_the_result_of_the_match_under_the_cursor(window, page, qtbot) -> None:
    row = page.focused_row()

    qtbot.keyClick(QApplication.focusWidget(), "w")

    dialog = page.dialog
    assert isinstance(dialog, ResultDialog)
    assert dialog.match.id == row.match_id
    assert row.match.home_team in {
        label.text() for label in dialog.findChildren(type(dialog.heading))
    }


def test_two_digits_fill_the_result_and_enter_saves_it(window, page, qtbot, notices=None) -> None:
    row = page.focused_row()
    page.ask_result(row.match_id)
    dialog = page.dialog
    qtbot.waitUntil(dialog.home.hasFocus, timeout=2000)
    assert not dialog.save.isEnabled()  # nothing to save yet

    qtbot.keyClick(dialog.home, "2")
    qtbot.waitUntil(dialog.away.hasFocus, timeout=2000)
    assert not dialog.save.isEnabled()  # half a result is not a result
    qtbot.keyClick(dialog.away, "1")
    qtbot.waitUntil(dialog.save.hasFocus, timeout=2000)
    assert dialog.score == Score(2, 1) and dialog.save.isEnabled()

    qtbot.keyClick(dialog.save, Qt.Key.Key_Return)
    finish_dialog(qtbot, page)

    match = window.controller.match(row.match_id)
    assert match.score == Score(2, 1) and match.status is MatchStatus.FINISHED
    assert "Zapisano wynik 2:1" in window.toasts.texts
    assert row._result.text() == "2:1"  # the card shows it without being rebuilt


def test_the_side_arrows_move_between_the_two_fields(window, page, qtbot) -> None:
    page.ask_result(page.focused_row().match_id)
    dialog = page.dialog
    qtbot.waitUntil(dialog.home.hasFocus, timeout=2000)

    qtbot.keyClick(dialog.home, Qt.Key.Key_Right)
    qtbot.waitUntil(dialog.away.hasFocus, timeout=2000)
    qtbot.keyClick(dialog.away, Qt.Key.Key_Left)
    qtbot.waitUntil(dialog.home.hasFocus, timeout=2000)


def test_escape_leaves_the_match_as_it_was(window, page, qtbot) -> None:
    row = page.focused_row()
    page.ask_result(row.match_id)
    qtbot.keyClick(page.dialog.home, "3")
    qtbot.keyClick(page.dialog.away, "3")

    qtbot.keyClick(page.dialog, Qt.Key.Key_Escape)
    finish_dialog(qtbot, page)

    assert window.controller.match(row.match_id).status is MatchStatus.SCHEDULED
    assert "Zapisano wynik 3:3" not in window.toasts.texts


def test_a_result_already_there_is_shown_and_can_be_corrected(window, page, qtbot) -> None:
    row = page.focused_row()
    window.controller.enter_result(row.match_id, Score(1, 0))
    page.ask_result(row.match_id)
    dialog = page.dialog

    assert dialog.score == Score(1, 0) and dialog.save.isEnabled()
    qtbot.keyClick(dialog.home, "2")
    qtbot.keyClick(dialog.away, "2")
    qtbot.keyClick(dialog.save, Qt.Key.Key_Return)
    finish_dialog(qtbot, page)

    assert window.controller.match(row.match_id).score == Score(2, 2)


def test_the_button_opens_it_without_taking_the_cursor_off_the_card(window, page, qtbot) -> None:
    row = page.focused_row()
    assert page._result_button.focusPolicy() == Qt.FocusPolicy.NoFocus

    qtbot.mouseClick(page._result_button, CLICK)

    assert page.dialog.match.id == row.match_id
    qtbot.keyClick(page.dialog, Qt.Key.Key_Escape)
    finish_dialog(qtbot, page)
    assert page.focused_row() is row


def test_with_no_card_chosen_the_player_is_asked_to_choose_one(window, page, qtbot) -> None:
    window.show_page("ranking", animate=False)
    focus(qtbot, window.ranking_page.rows[0])

    page.enter_result_for_focused()

    assert page.dialog is None
    assert "Wybierz mecz, którego wynik chcesz wpisać" in window.toasts.texts


def test_a_finished_matchday_takes_no_more_results(window, page, qtbot) -> None:
    page.switch_matchday(-1)  # the played one
    assert window.controller.is_finished(page.matchday_id)

    qtbot.keyClick(QApplication.focusWidget(), "w")
    page.ask_result(page.rows[0].match_id)

    assert page.dialog is None
    assert not page._actions["result"].isEnabled()
    assert not page._result_button.isEnabled()
    assert "W wynik" not in page._hints.text()


def test_the_demo_takes_typed_results_too(window, page, qtbot) -> None:
    window.toggle_demo()
    qtbot.waitUntil(lambda: page.focused_row() is not None, timeout=2000)
    row = page.focused_row()

    page.ask_result(row.match_id)
    qtbot.keyClick(page.dialog.home, "1")
    qtbot.keyClick(page.dialog.away, "0")
    qtbot.keyClick(page.dialog.save, Qt.Key.Key_Return)
    finish_dialog(qtbot, page)

    assert window.controller.match(row.match_id).score == Score(1, 0)


def test_asking_again_replaces_the_dialog_that_is_open(window, page, qtbot) -> None:
    first_row, second_row = page.rows[0], page.rows[1]
    page.ask_result(first_row.match_id)
    first = page.dialog

    page.ask_result(second_row.match_id)

    assert page.dialog is not first and page.dialog.match.id == second_row.match_id
    assert not first.isVisible()


# ------------------------------------------------------------------- the card menu


def right_click(row) -> None:
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, QPoint(10, 10), row.mapToGlobal(QPoint(10, 10))
    )
    QApplication.sendEvent(row, event)


def test_the_right_button_on_a_card_opens_its_menu(window, page, qtbot) -> None:
    right_click(page.rows[0])

    menu = page.menu
    assert [a.text().split("\t")[0] for a in menu.actions()] == ["Wpisz wynik…", "Postaw jokera"]
    assert menu.isVisible()
    menu.close()


def test_the_menu_opens_the_result_dialog(window, page, qtbot) -> None:
    row = page.rows[2]
    right_click(row)

    page.menu.actions()[0].trigger()

    assert page.dialog.match.id == row.match_id


def test_the_menu_puts_the_joker_on_a_card_with_a_prediction_and_takes_it_off(
    window, page, qtbot
) -> None:
    row = page.rows[0]
    row.focus_field(0)
    qtbot.keyClick(QApplication.focusWidget(), "2")
    qtbot.keyClick(QApplication.focusWidget(), "1")
    right_click(row)
    joker = page.menu.actions()[1]
    assert joker.isEnabled() and joker.text().startswith("Postaw")

    joker.trigger()
    assert row.joker

    right_click(row)
    assert page.menu.actions()[1].text().startswith("Zdejmij")
    page.menu.actions()[1].trigger()
    assert not row.joker


def test_the_menu_will_not_offer_a_joker_without_a_prediction(window, page, qtbot) -> None:
    right_click(page.rows[0])  # Kuba has predicted nothing in the open matchday

    assert not page.menu.actions()[1].isEnabled()


def test_the_menu_of_a_finished_matchday_offers_nothing(window, page, qtbot) -> None:
    page.switch_matchday(-1)

    right_click(page.rows[0])

    assert not any(action.isEnabled() for action in page.menu.actions())


# ---------------------------------------------------------------------- the notices


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(toast, "TOAST_MS", 120)
    monkeypatch.setattr(toast, "WARNING_MS", 400)
    monkeypatch.setattr(toast, "SLIDE_MS", 40)


def test_a_notice_sits_in_the_corner_of_the_window(window, qtbot) -> None:
    window.notify("Cześć")

    shown = window.toasts.toasts[-1]
    root = window.centralWidget()
    assert shown.isVisible() and shown.text == "Cześć"
    qtbot.waitUntil(
        lambda: (
            shown.pos().x() + shown.width() + toast.MARGIN == root.width()
            and shown.pos().y() + shown.height() + toast.MARGIN_BOTTOM == root.height()
        ),
        timeout=2000,
    )


def test_the_same_words_twice_make_one_notice(window) -> None:
    window.notify("Raz")
    window.notify("Raz")

    assert window.toasts.texts == ["Raz"]


def test_notices_stack_upward_without_touching(window, qtbot) -> None:
    window.notify("Pierwszy")
    window.notify("Drugi")
    qtbot.waitUntil(lambda: not window.toasts._slides, timeout=2000)

    first, second = window.toasts.toasts
    assert second.pos().y() > first.pos().y()  # the newest is at the bottom
    assert first.pos().y() + first.height() + toast.GAP <= second.pos().y()


def test_only_the_last_few_stay_on_screen(window) -> None:
    for number in range(toast.MAX_TOASTS + 2):
        window.notify(f"Wiadomość {number}")

    assert window.toasts.texts == [f"Wiadomość {n}" for n in range(2, toast.MAX_TOASTS + 2)]


def test_a_notice_goes_away_by_itself(window, qtbot, quick) -> None:
    window.notify("Zniknę")

    qtbot.waitUntil(lambda: window.toasts.texts == [], timeout=3000)


def test_a_warning_stays_longer_than_a_notice(window, qtbot, quick) -> None:
    window.notify("Zwykłe")
    window.notify("Uwaga", "warning")

    qtbot.waitUntil(lambda: window.toasts.texts == ["Uwaga"], timeout=3000)
    qtbot.waitUntil(lambda: window.toasts.texts == [], timeout=3000)


def test_a_click_dismisses_a_notice_and_the_ones_above_come_down(window, qtbot) -> None:
    window.notify("Dół")
    window.notify("Góra")
    qtbot.waitUntil(lambda: not window.toasts._slides, timeout=2000)
    upper, lower = window.toasts.toasts[0], window.toasts.toasts[1]
    start = upper.pos().y()

    qtbot.mouseClick(lower, CLICK)

    assert window.toasts.texts == ["Dół"]
    qtbot.waitUntil(lambda: upper.pos().y() > start, timeout=2000)


def test_the_notices_follow_the_corner_when_the_window_is_resized(window, qtbot) -> None:
    window.notify("Przy rogu")
    shown = window.toasts.toasts[-1]
    qtbot.waitUntil(lambda: not window.toasts._slides, timeout=2000)

    window.resize(window.width() + 150, window.height() + 90)

    root = window.centralWidget()
    qtbot.waitUntil(
        lambda: (
            shown.pos().x() + shown.width() + toast.MARGIN == root.width()
            and shown.pos().y() + shown.height() + toast.MARGIN_BOTTOM == root.height()
        ),
        timeout=2000,
    )


def test_a_warning_looks_different(window) -> None:
    window.notify("Zwykłe")
    window.notify("Ostrzeżenie", "warning")

    kinds = [t.property("kind") for t in window.toasts.toasts]
    assert kinds == ["info", "warning"]


def test_there_is_no_status_bar_left(window) -> None:
    assert window.findChildren(type(window.statusBar())) == [] or not window.statusBar().isVisible()


# ------------------------------------------------------------------ the cheat sheet


def test_f1_opens_the_keys_of_the_page_on_screen(window, qtbot) -> None:
    qtbot.keyClick(window, Qt.Key.Key_F1)

    dialog = window._help
    assert isinstance(dialog, HelpDialog) and dialog.page == "matchday"
    assert dialog.keys[: len(PAGES["matchday"][1])] == [keys for keys, _ in PAGES["matchday"][1]]
    assert dialog.keys[-len(GENERAL) :] == [keys for keys, _ in GENERAL]


def test_every_page_has_a_sheet_of_its_own(window, qtbot) -> None:
    assert set(PAGES) == {key for key, _ in WINDOW_PAGES}

    window.show_page("settings", animate=False)
    window.show_help()

    assert window._help.page == "settings"
    assert "A / U" in window._help.keys


def test_f1_closes_it_again_and_so_does_escape(window, qtbot) -> None:
    window.show_help()
    window._help.activateWindow()
    qtbot.waitActive(window._help)  # a shortcut only works in the window that has the keyboard
    qtbot.keyClick(window._help, Qt.Key.Key_F1)
    qtbot.waitUntil(lambda: window._help is None, timeout=2000)

    window.show_help()
    qtbot.keyClick(window._help, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: window._help is None, timeout=2000)


def test_asking_for_it_twice_does_not_stack_two_sheets(window, qtbot) -> None:
    window.show_help()
    window.show_help()

    qtbot.waitUntil(lambda: window._help is None, timeout=2000)


def test_the_keys_in_the_sheet_are_the_ones_the_window_listens_to(window) -> None:
    bound = {sequence.toString() for action in window.actions() for sequence in action.shortcuts()}

    for wanted in ("Ctrl+1", "Ctrl+4", "Ctrl+Left", "Ctrl+Right", "Ctrl+D", "Ctrl+Q", "F5", "F1"):
        assert QKeySequence(wanted).toString() in bound
    assert [keys for keys, _ in GENERAL][0].startswith("Ctrl+1")


# ----------------------------------------------------------------------- the icon


def test_the_icon_has_a_picture_for_every_size(window) -> None:
    icon = app_icon()

    assert not icon.isNull()
    for size in SIZES:
        assert not icon.pixmap(size, size).isNull()


def test_the_icon_is_a_green_ball_on_a_clear_background(window) -> None:
    image = app_icon().pixmap(64, 64).toImage()

    assert image.pixelColor(0, 0).alpha() == 0  # the corner is outside the ball
    assert image.pixelColor(14, 32).name() == PALETTE.accent  # the green of the pitch
    assert image.pixelColor(32, 32).name() == PALETTE.background  # the pentagon in the middle


def test_the_window_wears_the_icon(window) -> None:
    assert not window.windowIcon().isNull()


# ------------------------------------------------------- the page follows the cursor


def inside(scroll, widget) -> bool:
    """Whether the whole widget is in the part of the page the player can see."""
    visible = scroll.viewport().rect()
    top_left = widget.mapTo(scroll.viewport(), QPoint(0, 0))
    return visible.contains(top_left) and visible.contains(
        top_left + QPoint(widget.width() - 1, widget.height() - 1)
    )


def test_going_down_the_matchday_scrolls_the_page_after_the_cursor(window, page, qtbot) -> None:
    page._scroll.setMaximumHeight(150)  # not all the cards fit any more
    page.focus_first_gap()
    qtbot.waitUntil(lambda: page.focused_row() is not None, timeout=2000)
    last = page.rows[-1]
    assert not inside(page._scroll, last)

    for _ in range(len(page.rows)):
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)

    qtbot.waitUntil(last.has_focus_inside, timeout=2000)
    assert page._scroll.verticalScrollBar().value() > 0
    assert inside(page._scroll, last)


def test_and_back_up_again(window, page, qtbot) -> None:
    page._scroll.setMaximumHeight(150)
    page.rows[-1].focus_field(0)
    qtbot.waitUntil(page.rows[-1].has_focus_inside, timeout=2000)
    assert page._scroll.verticalScrollBar().value() > 0

    for _ in range(len(page.rows)):
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)

    qtbot.waitUntil(page.rows[0].has_focus_inside, timeout=2000)
    assert inside(page._scroll, page.rows[0])


def test_the_ranking_follows_the_cursor_too(window, qtbot) -> None:
    window.show_page("ranking", animate=False)
    ranking = window.ranking_page
    qtbot.waitUntil(lambda: ranking.focused_row() is not None, timeout=2000)
    ranking._scroll.setMaximumHeight(130)
    last = ranking.rows[-1]

    for _ in range(len(ranking.rows)):
        qtbot.keyClick(ranking.focused_row(), Qt.Key.Key_Down)

    qtbot.waitUntil(last.hasFocus, timeout=2000)
    assert ranking._scroll.verticalScrollBar().value() > 0
    assert inside(ranking._scroll, last)


def test_the_profile_follows_the_cursor_too(window, qtbot) -> None:
    window.show_page("profile", animate=False)
    profile = window.profile_page
    qtbot.waitUntil(lambda: profile.focused_line() is not None, timeout=2000)
    profile._scroll.setMaximumHeight(60)
    last = profile.lines[-1]

    for _ in range(len(profile.lines)):
        qtbot.keyClick(profile.focused_line(), Qt.Key.Key_Down)

    qtbot.waitUntil(last.hasFocus, timeout=2000)
    assert profile._scroll.verticalScrollBar().value() > 0
    assert inside(profile._scroll, last)


def test_the_settings_follow_the_cursor_down_to_the_players(window, qtbot) -> None:
    window.show_page("settings", animate=False)
    settings = window.settings_page
    keys = list(settings.rows)
    first = settings.rows[keys[0]].field
    qtbot.waitUntil(first.hasFocus, timeout=2000)

    settings._scroll.setMaximumHeight(200)  # a small window: most of the page is out of sight
    for key in keys[1:]:
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)
        qtbot.waitUntil(settings.rows[key].field.hasFocus, timeout=2000)
        assert inside(settings._scroll, settings.rows[key])  # every number is seen when reached
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)
    qtbot.waitUntil(settings.players.hasFocus, timeout=2000)

    assert settings._scroll.verticalScrollBar().value() > 0
    assert inside(settings._scroll, settings.players)


def test_the_cards_fit_the_page_at_the_smallest_window_even_with_a_long_name(
    window, page, qtbot
) -> None:
    window.resize(window.minimumWidth(), window.minimumHeight())
    long_name = "Wolverhampton Wanderers & Hove Albion United"
    row = page.rows[0]
    row._home_team.setText(long_name)
    qtbot.wait(100)

    assert page._scroll.horizontalScrollBar().maximum() == 0  # nothing to scroll sideways
    assert row.width() <= page._scroll.viewport().width()
    assert row._home_team.toolTip() == long_name  # the whole name is still there to read


def test_a_name_that_does_not_fit_ends_in_an_ellipsis(qtbot) -> None:
    from typerapp_gui.widgets.elided_label import ElidedLabel

    label = ElidedLabel("Wolverhampton Wanderers")
    qtbot.addWidget(label)
    label.resize(80, 20)
    label.show()

    shown = label.fontMetrics().elidedText(label.text(), Qt.TextElideMode.ElideRight, 80)
    assert shown.endswith("…") and label.minimumSizeHint().width() < 80


# ------------------------------------------------------ room for the names, and the taskbar


def test_while_nothing_is_played_the_result_and_points_columns_give_their_room(
    window, page, qtbot
) -> None:
    assert all(row.match.status is MatchStatus.SCHEDULED for row in page.rows)
    assert not any(not row._result.isHidden() for row in page.rows)
    assert not any(not row._points_label.isHidden() for row in page.rows)
    assert not page.outcome_visible


def test_the_columns_come_back_for_every_card_once_a_result_lands(window, page, qtbot) -> None:
    window.controller.enter_result(page.rows[0].match_id, Score(1, 0))

    assert all(not row._result.isHidden() and not row._points_label.isHidden() for row in page.rows)
    assert page.outcome_visible


def test_a_played_matchday_shows_them_from_the_start(window, page, qtbot) -> None:
    page.switch_matchday(-1)

    assert page.outcome_visible
    assert all(not row._result.isHidden() for row in page.rows)


def test_without_those_columns_the_names_have_the_room(window, page, qtbot) -> None:
    widths_without = [row._home_team.width() for row in page.rows]
    window.controller.enter_result(page.rows[0].match_id, Score(1, 0))
    qtbot.wait(50)

    widths_with = [row._home_team.width() for row in page.rows]
    assert all(without > with_ for without, with_ in zip(widths_without, widths_with, strict=True))


def test_the_taskbar_is_told_which_application_this_is(monkeypatch) -> None:
    import ctypes
    import sys
    from types import SimpleNamespace

    from typerapp_gui.__main__ import APP_ID, claim_taskbar_identity

    told: list[str] = []
    shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=told.append)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(shell32=shell32), raising=False)
    monkeypatch.setattr(sys, "platform", "win32")

    claim_taskbar_identity()

    assert told == [APP_ID]


def test_other_systems_have_no_taskbar_identity_to_claim(monkeypatch) -> None:
    import ctypes
    import sys
    from types import SimpleNamespace

    from typerapp_gui.__main__ import claim_taskbar_identity

    told: list[str] = []
    shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=told.append)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(shell32=shell32), raising=False)
    monkeypatch.setattr(sys, "platform", "linux")

    claim_taskbar_identity()

    assert told == []


def test_a_taskbar_that_refuses_does_not_stop_the_start(monkeypatch) -> None:
    import ctypes
    import sys
    from types import SimpleNamespace

    from typerapp_gui.__main__ import claim_taskbar_identity

    def refuse(_id: str) -> None:
        raise OSError("no")

    shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=refuse)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(shell32=shell32), raising=False)
    monkeypatch.setattr(sys, "platform", "win32")

    claim_taskbar_identity()  # does not raise
