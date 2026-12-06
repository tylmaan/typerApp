"""Interface tests driven by Textual's Pilot: real key presses against a real app.

Each test runs the app headless on an in-memory database, so the whole path from a keystroke
to a row in SQLite is covered.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from datetime import timedelta

import pytest
from textual.color import Color
from textual.widgets import Label, ListItem, ListView

from typerapp_core.controller import TyperController, season_for
from typerapp_core.demo import LEAGUE as DEMO_LEAGUE
from typerapp_core.demo import OPEN_MATCHDAY, PLAYED_MATCHDAY, seed_demo_data
from typerapp_core.events import EventBus
from typerapp_core.models import (
    Match,
    Matchday,
    MatchStatus,
    Prediction,
    Score,
    ScoringRules,
    utc_now,
)
from typerapp_core.providers.base import ProviderUnavailable
from typerapp_core.repository import Repository
from typerapp_core.session import Session
from typerapp_text.messages import why_cannot_sync
from typerapp_tui.app import TyperApp
from typerapp_tui.screens.dialogs import ResultPrompt, parse_result
from typerapp_tui.screens.main_menu import MainMenuScreen
from typerapp_tui.screens.matchday import MatchdayScreen
from typerapp_tui.screens.profile import ProfileScreen
from typerapp_tui.screens.ranking import RankingScreen
from typerapp_tui.screens.settings import SettingsScreen
from typerapp_tui.widgets.match_row import AWAY_FIELD_COLUMN, HOME_FIELD_COLUMN, MatchRow
from typerapp_tui.widgets.ranking_row import RankingRow
from typerapp_tui.widgets.setting_row import SettingRow

from helpers import FakeProvider, fetched


@pytest.fixture(autouse=True)
def no_swallowed_errors(caplog: pytest.LogCaptureFixture):
    """The event bus logs and swallows handler errors; here they must fail the test."""
    yield
    broken = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert not broken, broken[0].getMessage()


#: The demo league's season, which tracks the real calendar like any other league's would.
DEMO_SEASON = season_for(utc_now())


def build(*, demo: bool = True, provider=None) -> tuple[Repository, TyperApp]:
    repository = Repository()
    if demo:
        seed_demo_data(repository)
    controller = TyperController(repository, EventBus(), provider=provider)
    return repository, TyperApp(controller)


def run(scenario: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(scenario())


def item_text(screen: MainMenuScreen, key: str) -> str:
    item = screen.query_one(f"#menu-{key}", ListItem)
    return str(item.query_one(Label).content)


def open_matchday_id(controller: TyperController) -> int:
    matchday = next(day for day in controller.matchdays() if day.number == OPEN_MATCHDAY)
    return matchday.id or 0


def test_menu_opens_with_live_hints() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test():
            screen = app.screen
            assert isinstance(screen, MainMenuScreen)
            assert f"Typuj kolejkę {OPEN_MATCHDAY}" in item_text(screen, "matchday")
            assert "zamknięcie za" in item_text(screen, "matchday")
            assert "pkt" in item_text(screen, "ranking")
            assert "Kuba" in str(screen.query_one("#player-bar").content)
        repository.close()

    run(scenario)


def test_empty_database_offers_the_demo() -> None:
    async def scenario() -> None:
        repository, app = build(demo=False)
        async with app.run_test() as pilot:
            screen = app.screen
            assert isinstance(screen, MainMenuScreen)
            assert "Wczytaj dane demo" in item_text(screen, "demo")

            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert app.demo
            assert not app.controller.is_empty()
            assert f"Typuj kolejkę {OPEN_MATCHDAY}" in item_text(screen, "matchday")
            assert repository.is_empty()  # the real database got nothing out of it
        repository.close()

    run(scenario)


def test_a_player_can_be_added_from_an_empty_database() -> None:
    async def scenario() -> None:
        repository, app = build(demo=False)
        async with app.run_test() as pilot:
            await pilot.press("down", "enter")  # "Dodaj gracza"
            await pilot.pause()

            await pilot.press("K", "u", "b", "a", "enter")
            await pilot.pause()

            assert [player.name for player in app.controller.players()] == ["Kuba"]
            assert app.controller.active_player().name == "Kuba"  # type: ignore[union-attr]
            assert "Kuba" in str(app.screen.query_one("#player-bar").content)
        repository.close()

    run(scenario)


def test_arrow_hands_the_keyboard_to_the_next_player() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("right")
            await pilot.pause()

            assert app.controller.active_player().name != "Kuba"  # type: ignore[union-attr]
            assert "Kuba" not in str(app.screen.query_one("#player-bar").content)
        repository.close()

    run(scenario)


def test_enter_opens_the_matchday() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, MatchdayScreen)
            assert len(app.screen.query(MatchRow)) == 5
            assert isinstance(app.screen.focused, MatchRow)
        repository.close()

    run(scenario)


def test_two_keystrokes_save_a_prediction() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            row = app.screen.focused
            assert isinstance(row, MatchRow)

            await pilot.press("2")
            await pilot.press("1")
            await pilot.pause()

            saved = app.controller.predictions(open_matchday_id(app.controller))
            assert saved[row.match_id].score == Score(2, 1)
            assert row.saved
        repository.close()

    run(scenario)


def test_half_a_score_is_not_saved_yet() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()

            await pilot.press("3")
            await pilot.pause()

            assert app.controller.predictions(open_matchday_id(app.controller)) == {}
        repository.close()

    run(scenario)


def test_plus_and_minus_adjust_the_focused_field() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            row = app.screen.focused
            assert isinstance(row, MatchRow)

            await pilot.press("1", "1")  # 1:1, focus sits on the away field
            await pilot.press("plus", "plus")
            await pilot.pause()

            saved = app.controller.predictions(open_matchday_id(app.controller))
            assert saved[row.match_id].score == Score(1, 3)

            await pilot.press("minus", "minus", "minus", "minus")  # never goes below zero
            await pilot.pause()
            saved = app.controller.predictions(open_matchday_id(app.controller))
            assert saved[row.match_id].score == Score(1, 0)
        repository.close()

    run(scenario)


def test_arrows_move_between_matches_and_fields() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            first = app.screen.focused
            assert isinstance(first, MatchRow)

            await pilot.press("down")
            await pilot.pause()
            second = app.screen.focused
            assert isinstance(second, MatchRow)
            assert second.match_id != first.match_id

            await pilot.press("right")
            assert second.field == 1
            await pilot.press("left")
            assert second.field == 0
        repository.close()

    run(scenario)


def test_joker_needs_a_prediction_then_moves() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            first = app.screen.focused
            assert isinstance(first, MatchRow)

            await pilot.press("j")  # nothing predicted yet
            await pilot.pause()
            assert not first.joker

            await pilot.press("1", "0", "j")
            await pilot.pause()
            assert first.joker

            await pilot.press("down", "2", "2", "j")
            await pilot.pause()
            second = app.screen.focused
            assert isinstance(second, MatchRow)
            assert second.joker
            assert not first.joker  # only one joker per matchday
        repository.close()

    run(scenario)


def test_switching_player_reloads_the_rows_in_place() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            rows = list(app.screen.query(MatchRow))
            assert not any(row.saved for row in rows)  # Kuba has not predicted yet

            ala = next(player for player in app.controller.players() if player.name == "Ala")
            app.controller.set_active_player(ala.id)
            await pilot.pause()

            assert all(row.saved for row in app.screen.query(MatchRow))
            assert app.screen.query(MatchRow).first() is rows[0]  # same widgets, new values
        repository.close()

    run(scenario)


def test_escape_goes_back_to_the_menu() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, MatchdayScreen)

            await pilot.press("escape")
            await pilot.pause()

            assert isinstance(app.screen, MainMenuScreen)
        repository.close()

    run(scenario)


def test_summary_counts_the_predictions() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            summary = app.screen.query_one("#matchday-summary")
            assert "Wytypowano 0 z 5 meczów" in str(summary.content)

            await pilot.press("2", "1")
            await pilot.pause()

            assert "Wytypowano 1 z 5 meczów" in str(summary.content)
        repository.close()

    run(scenario)


# ------------------------------------------------------------------- ranking


def test_ranking_lists_every_player() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "enter")
            await pilot.pause()

            assert isinstance(app.screen, RankingScreen)
            rows = list(app.screen.query(RankingRow))
            assert len(rows) == 5
            assert "ranking ogolny" in str(app.screen.query_one("#ranking-title").content).replace(
                "ogólny", "ogolny"
            )
            assert rows[0].entry.position == 1
            assert rows[0].entry.points >= rows[-1].entry.points
        repository.close()

    run(scenario)


def test_arrows_switch_between_overall_and_matchdays() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "enter")
            await pilot.pause()
            title = app.screen.query_one("#ranking-title")

            await pilot.press("right")
            await pilot.pause()
            assert f"kolejka {PLAYED_MATCHDAY}" in str(title.content)

            await pilot.press("left")
            await pilot.pause()
            assert "ranking" in str(title.content)
        repository.close()

    run(scenario)


def test_changing_the_rules_reorders_the_ranking() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "enter")
            await pilot.pause()
            before = [row.player_id for row in app.screen.query(RankingRow)]

            # Pay only for goal differences: a different player should come out on top.
            app.controller.save_rules(
                ScoringRules(
                    exact_score=0,
                    goal_difference=50,
                    correct_outcome=0,
                    both_teams_scored=0,
                    total_goals=0,
                    matchday_sweep=0,
                )
            )
            await pilot.pause()

            rows = list(app.screen.query(RankingRow))
            assert [row.player_id for row in rows] != before
            # Strict: both the order of the widgets and their contents have to match the
            # recomputed table, so a half-finished update cannot pass unnoticed.
            assert [row.entry for row in rows] == list(app.controller.ranking())
            assert any(row.delta != 0 for row in rows)
        repository.close()

    run(scenario)


def test_enter_on_a_ranking_row_opens_that_profile() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "enter")
            await pilot.pause()
            leader = list(app.screen.query(RankingRow))[0].player_id

            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, ProfileScreen)
            assert app.screen.player_id == leader
        repository.close()

    run(scenario)


# ------------------------------------------------------------------- profile


def test_profile_shows_statistics_and_matchdays() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "enter")
            await pilot.pause()

            assert isinstance(app.screen, ProfileScreen)
            assert "Kuba" in str(app.screen.query_one("#profile-name").content)
            assert "pkt" in str(app.screen.query_one("#profile-headline").content)
            assert "joker" in str(app.screen.query_one("#profile-extras").content)
            assert len(app.screen.query_one("#profile-matchdays", ListView).children) == 2
        repository.close()

    run(scenario)


def test_profile_opens_a_matchday_read_only() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "enter")  # ranking
            await pilot.pause()
            await pilot.press("enter")  # profile of the leader, who is not the active player
            await pilot.pause()
            viewed = app.screen.player_id

            await pilot.press("enter")  # first matchday on the list
            await pilot.pause()

            assert isinstance(app.screen, MatchdayScreen)
            assert app.screen.player_id == viewed
            assert not app.screen.is_own_matchday
            assert all(not row.editable for row in app.screen.query(MatchRow))
        repository.close()

    run(scenario)


# ------------------------------------------------------------------ settings


def test_settings_show_the_current_rules() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()

            assert isinstance(app.screen, SettingsScreen)
            rows = {row.key: row.value for row in app.screen.query(SettingRow)}
            assert rows["exact_score"] == 5
            assert rows["prediction_deadline_minutes"] == 5
            assert len(app.screen.query_one("#settings-players", ListView).children) == 5
        repository.close()

    run(scenario)


def test_typing_a_number_saves_the_rule_and_recomputes_the_ranking() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()
            before = app.controller.ranking()[0].points

            await pilot.press("9")
            await pilot.pause()

            assert app.controller.rules().exact_score == 9
            assert repository.scoring_rules().exact_score == 9
            assert app.controller.ranking()[0].points != before
        repository.close()

    run(scenario)


def test_digits_accumulate_in_a_setting() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()
            deadline = app.screen.query_one("#setting-prediction_deadline_minutes", SettingRow)
            deadline.focus()
            await pilot.pause()

            await pilot.press("6", "0")
            await pilot.pause()

            assert app.controller.rules().prediction_deadline_minutes == 60
        repository.close()

    run(scenario)


def test_plus_and_minus_respect_the_limits() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()
            multiplier = app.screen.query_one("#setting-joker_multiplier", SettingRow)
            multiplier.focus()
            await pilot.pause()

            await pilot.press("minus", "minus", "minus")
            await pilot.pause()

            assert app.controller.rules().joker_multiplier == 1  # never below one
        repository.close()

    run(scenario)


def test_defaults_can_be_restored() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()
            await pilot.press("9")
            await pilot.pause()

            await pilot.press("r")
            await pilot.pause()
            await pilot.click("#yes")
            await pilot.pause()

            assert app.controller.rules() == ScoringRules()
            rows = {row.key: row.value for row in app.screen.query(SettingRow)}
            assert rows["exact_score"] == 5
        repository.close()

    run(scenario)


def test_a_player_can_be_deleted_after_confirmation() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()
            listing = app.screen.query_one("#settings-players", ListView)
            listing.focus()
            listing.index = 0
            await pilot.pause()
            doomed = str(listing.children[0].query_one(Label).content).strip(" \u25b8")

            await pilot.press("u")
            await pilot.pause()
            await pilot.click("#yes")
            await pilot.pause()

            names = [player.name for player in app.controller.players()]
            assert doomed not in names
            assert len(names) == 4
        repository.close()

    run(scenario)


# ------------------------------------------------------------ results and sync


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2:1", Score(2, 1)),
        (" 2 : 1 ", Score(2, 1)),
        ("2-1", Score(2, 1)),
        ("2 1", Score(2, 1)),
        ("10:0", Score(10, 0)),
        ("", None),
        ("2:", None),
        ("dwa:jeden", None),
        ("2:1:1", None),
    ],
)
def test_result_is_parsed_the_way_people_type_it(text: str, expected: Score | None) -> None:
    assert parse_result(text) == expected


def test_a_result_can_be_typed_in_by_hand() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            row = app.screen.focused
            assert isinstance(row, MatchRow)
            match_id = row.match_id

            await pilot.press("w")
            await pilot.pause()
            await pilot.press("3", ":", "0", "enter")
            await pilot.pause()

            stored = repository.match(match_id)
            assert stored is not None and stored.score == Score(3, 0)
            assert stored.is_settled
        repository.close()

    run(scenario)


def test_a_typed_result_awards_points_and_shows_them() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            row = app.screen.focused
            assert isinstance(row, MatchRow)
            match_id = row.match_id
            await pilot.press("2", "1")  # Kuba types 2:1
            await pilot.pause()

            await pilot.press("w")
            await pilot.pause()
            await pilot.press("2", ":", "1", "enter")
            await pilot.pause()

            assert app.controller.ranking()[0].points > 0
            updated = next(r for r in app.screen.query(MatchRow) if r.match_id == match_id)
            assert updated.points == 7  # exact score plus both bonuses
            assert not updated.editable  # a settled match cannot be predicted any more
        repository.close()

    run(scenario)


def test_nonsense_in_the_result_dialog_is_refused() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            row = app.screen.focused
            assert isinstance(row, MatchRow)

            await pilot.press("w")
            await pilot.pause()
            await pilot.press("x", "enter")
            await pilot.pause()

            assert repository.match(row.match_id).score is None  # type: ignore[union-attr]
            assert isinstance(app.screen, ResultPrompt)  # the dialog stays open
        repository.close()

    run(scenario)


def test_without_a_source_syncing_only_explains_itself() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            assert not app.controller.can_sync()

            await pilot.press("s")
            await pilot.pause()

            assert app.controller.last_sync() is None
        repository.close()

    run(scenario)


def test_pressing_s_fetches_and_rebuilds_the_matchday() -> None:
    async def scenario() -> None:
        provider = FakeProvider()  # nothing to deliver on start-up
        repository, app = build(provider=provider)
        async with app.run_test() as pilot:
            await app.workers.wait_for_complete()  # the app syncs once on start
            await pilot.press("enter")  # the open matchday
            await pilot.pause()
            before = len(app.screen.query(MatchRow))

            provider.matches = {
                13: [
                    fetched("Chelsea", "Liverpool", external_id="demo-2-0"),  # already known
                    fetched("Leeds", "Burnley", external_id="new-1"),  # brand new
                ]
            }
            provider.asked.clear()
            await pilot.press("s")
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert provider.asked == [(DEMO_LEAGUE, DEMO_SEASON)]  # one request, the whole season
            assert app.controller.last_sync() is not None
            assert len(app.screen.query(MatchRow)) == before + 1
        repository.close()

    run(scenario)


def test_a_result_from_the_sync_lands_on_the_screen() -> None:
    async def scenario() -> None:
        provider = FakeProvider()
        repository, app = build(provider=provider)
        async with app.run_test() as pilot:
            await app.workers.wait_for_complete()
            await pilot.press("enter")
            await pilot.pause()
            row = app.screen.focused
            assert isinstance(row, MatchRow)
            await pilot.press("2", "1")
            await pilot.pause()
            match = repository.match(row.match_id)
            assert match is not None

            provider.matches = {
                13: [
                    fetched(
                        match.home_team,
                        match.away_team,
                        status=MatchStatus.FINISHED,
                        score=Score(2, 1),
                        external_id=match.external_id or "x",
                        kickoff=match.kickoff,
                    )
                ]
            }
            await pilot.press("s")
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert repository.match(row.match_id).score == Score(2, 1)  # type: ignore[union-attr]
            assert app.controller.ranking()[0].points > 0
        repository.close()

    run(scenario)


def test_a_failing_source_does_not_break_the_screen() -> None:
    async def scenario() -> None:
        provider = FakeProvider(error=ProviderUnavailable("brak sieci"))
        repository, app = build(provider=provider)
        async with app.run_test() as pilot:
            await pilot.press("s")
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert app.controller.last_sync() is None
            assert isinstance(app.screen, MainMenuScreen)
        repository.close()

    run(scenario)


def test_league_can_be_picked_in_the_settings() -> None:
    async def scenario() -> None:
        provider = FakeProvider()
        repository, app = build(provider=provider)
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")  # settings
            await pilot.pause()

            await pilot.press("l")
            await pilot.pause()
            listing = app.screen.query_one("#league-list", ListView)
            listing.index = 1  # the second entry, whatever the list happens to start with
            expected = str(listing.children[1].query_one(Label).content)
            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()

            league = app.controller.league()
            assert league is not None
            assert league[0] in expected
            assert "/" in league[1]  # the season, written 2026/27
        repository.close()

    run(scenario)


# --------------------------------------------------- bugs reported after stage 5


def test_q_leaves_the_app() -> None:
    # Textual does not pass a screen binding's action up to the app, so the menu needs
    # its own action_quit. Without it the key did nothing at all.
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("q")
            await pilot.pause()

            assert app._exit
        repository.close()

    run(scenario)


def test_matchday_can_be_switched_without_leaving_the_screen() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            first = app.screen.matchday_id

            await pilot.press("shift+right")
            await pilot.pause()
            second = app.screen.matchday_id

            await pilot.press("]")
            await pilot.pause()

            assert second != first
            assert app.screen.matchday_id == first  # two matchdays, so it wraps around
            assert len(app.screen.query(MatchRow)) == 5
        repository.close()

    run(scenario)


def test_switching_shows_the_other_matchdays_matches() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            before = {row.match.home_team for row in app.screen.query(MatchRow)}

            await pilot.press("[")
            await pilot.pause()

            after = {row.match.home_team for row in app.screen.query(MatchRow)}
            assert before != after
            assert "1/2" in str(app.screen.query_one("#matchday-title").content) or "2/2" in str(
                app.screen.query_one("#matchday-title").content
            )
        repository.close()

    run(scenario)


BIG_FIVE_AND_CHAMPIONS_LEAGUE = [
    "Premier League",
    "Serie A",
    "La Liga",
    "Bundesliga",
    "Ligue 1",
    "Liga Mistrzów",
]


def picker_names(app: TyperApp) -> list[str]:
    """The league names in the open picker, with the season tag stripped off."""
    return [
        str(item.query_one(Label).content).split("  [dim]")[0].lstrip("▸ ").strip()
        for item in app.screen.query_one("#league-list", ListView).children
    ]


def test_the_league_picker_offers_only_the_big_five_and_the_champions_league() -> None:
    async def scenario() -> None:
        # The database holds the old demo league too, and leagues from earlier clicking.
        repository, app = build(provider=FakeProvider())
        repository.upsert_matchday(
            Matchday(league="Mistrzostwa świata", season="2026/27", number=2)
        )
        repository.upsert_matchday(Matchday(league="Eredivisie", season="2026/27", number=4))
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")  # settings
            await pilot.pause()

            await pilot.press("l")
            await pilot.pause()

            assert picker_names(app) == BIG_FIVE_AND_CHAMPIONS_LEAGUE
        repository.close()

    run(scenario)


def test_a_stored_league_is_offered_for_the_season_it_was_stored_in() -> None:
    async def scenario() -> None:
        repository, app = build(provider=FakeProvider())
        repository.upsert_matchday(Matchday(league="Serie A", season="2025/26", number=3))
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()

            await pilot.press("l")
            await pilot.pause()

            names = picker_names(app)
            assert names.count("Serie A") == 2  # last season's, and the current one
            assert all(names.count(name) == 1 for name in names if name != "Serie A")

            listing = app.screen.query_one("#league-list", ListView)
            older = next(
                index
                for index, item in enumerate(listing.children)
                if "2025/26" in str(item.query_one(Label).content)
            )
            listing.index = older
            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert app.controller.league() == ("Serie A", "2025/26")
        repository.close()

    run(scenario)


def test_demo_data_can_be_removed_from_the_settings() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()
            assert app.controller.has_demo_data()

            await pilot.press("d")
            await pilot.pause()
            await pilot.click("#yes")
            await pilot.pause()

            assert not app.controller.has_demo_data()
            assert app.controller.players() == []
            assert app.controller.matchdays() == []
            assert app.controller.league() is None
            assert repository.is_empty()
        repository.close()

    run(scenario)


def test_removing_the_demo_leaves_other_leagues_alone() -> None:
    async def scenario() -> None:
        provider = FakeProvider({8: [fetched()]})
        repository, app = build(provider=provider)
        async with app.run_test() as pilot:
            app.controller.set_league("Premier League", "2026/27")
            app.controller.sync()
            app.controller.add_player("Marek")
            app.controller.set_league(DEMO_LEAGUE, DEMO_SEASON)
            await pilot.pause()

            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()
            await pilot.press("d")
            await pilot.pause()
            await pilot.click("#yes")
            await pilot.pause()

            assert [p.name for p in app.controller.players()] == ["Marek"]
            assert app.controller.active_player().name == "Marek"  # type: ignore[union-attr]
            assert app.controller.league() == ("Premier League", "2026/27")
            assert [d.number for d in app.controller.matchdays()] == [8]
        repository.close()

    run(scenario)


def test_a_fetched_league_can_be_cleared_without_touching_the_players() -> None:
    async def scenario() -> None:
        provider = FakeProvider({8: [fetched()]})
        repository, app = build(provider=provider)
        async with app.run_test() as pilot:
            app.controller.set_league("Premier League", "2026/27")
            app.controller.sync()
            await pilot.pause()

            await pilot.press("down", "down", "down", "enter")
            await pilot.pause()
            await pilot.press("d")
            await pilot.pause()
            await pilot.click("#yes")
            await pilot.pause()

            assert app.controller.known_leagues() == [(DEMO_LEAGUE, DEMO_SEASON)]
            assert len(app.controller.players()) == 5  # the demo players are untouched
        repository.close()

    run(scenario)


def test_the_menu_shows_only_your_own_standing() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test():
            screen = app.screen
            assert isinstance(screen, MainMenuScreen)
            hint = item_text(screen, "ranking")

            # Kuba is second in the demo, so the leader used to be named here as well.
            assert "miejsce" in hint and "pkt" in hint
            assert "Ala" not in hint
        repository.close()

    run(scenario)


def test_the_demo_league_does_not_try_to_fetch_anything() -> None:
    async def scenario() -> None:
        repository, app = build(provider=FakeProvider())
        app.controller.provider.supports = lambda league: "demo" not in league  # type: ignore[method-assign]
        async with app.run_test() as pilot:
            await app.workers.wait_for_complete()
            assert not app.controller.can_sync()

            await pilot.press("s")
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert app.controller.last_sync() is None
            assert app.screen.query(MatchRow) is not None  # the app is still usable
        repository.close()

    run(scenario)


async def wait_for_points(pilot, row: MatchRow, expected: int) -> None:
    """Let a row count its points up, however long the machine takes over it."""
    for _ in range(100):
        if row.points == expected:
            return
        await pilot.pause(0.05)
    raise AssertionError(f"the row stopped at {row.points} instead of {expected}")


def test_points_count_up_when_a_result_lands() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            row = app.screen.focused
            assert isinstance(row, MatchRow)
            await pilot.press("2", "1")  # exact score, worth seven points
            await pilot.pause()

            await pilot.press("w")
            await pilot.pause()
            await pilot.press("2", ":", "1", "enter")
            await pilot.pause()

            # The row ends up showing what the prediction was worth. It gets there by counting
            # up on a timer, so wait for it: right after the result the number is still on its
            # way, and how far it has got depends on how fast the machine is.
            await wait_for_points(pilot, row, 7)

            # The counting itself: it starts at zero and climbs there.
            row.award(7)
            assert row.points == 0
            await wait_for_points(pilot, row, 7)
        repository.close()

    run(scenario)


def test_the_countdown_gets_louder_near_the_deadline() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            countdown = app.screen.query_one("#matchday-countdown")
            assert not countdown.has_class("-soon")

            deadline = app.controller.deadline(app.screen.matchday_id)
            app.controller.clock = lambda: deadline - timedelta(minutes=30)
            app.screen._refresh_countdown()
            assert countdown.has_class("-soon") and not countdown.has_class("-urgent")

            app.controller.clock = lambda: deadline - timedelta(minutes=2)
            app.screen._refresh_countdown()
            assert countdown.has_class("-urgent")
        repository.close()

    run(scenario)


def test_clicking_a_score_field_selects_it() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()
            row = app.screen.query(MatchRow).first()

            await pilot.click(row, offset=(AWAY_FIELD_COLUMN + 2, 0))
            await pilot.pause()
            assert row.has_focus and row.field == 1

            await pilot.click(row, offset=(HOME_FIELD_COLUMN + 1, 0))
            await pilot.pause()
            assert row.field == 0
        repository.close()

    run(scenario)


def test_the_menu_shows_a_logo() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test():
            logo = str(app.screen.query_one("#logo").content)
            assert logo.count("\n") == 2  # three lines, whatever they draw
        repository.close()

    run(scenario)


# ----------------------------------------------------------------- demo mode


def build_session(*, rng_seed: int = 7) -> tuple[Repository, Session]:
    """A real database with some data in it, and a session with a seeded simulation."""
    repository = Repository()
    seed_demo_data(repository)
    controller = TyperController(repository, EventBus())
    return repository, Session(controller, rng=random.Random(rng_seed))


async def choose(pilot, key: str) -> None:
    """Pick a main menu entry by its key, however many there are above it."""
    menu = pilot.app.screen.query_one("#menu", ListView)
    menu.index = [item.id for item in menu.children].index(f"menu-{key}")
    await pilot.press("enter")
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()


def test_the_menu_offers_the_demo_next_to_real_data() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test():
            screen = app.screen
            assert isinstance(screen, MainMenuScreen)
            assert "Tryb demo" in item_text(screen, "demo")
            assert not app.demo
        repository.close()

    run(scenario)


def test_demo_mode_swaps_the_data_and_leaving_brings_it_back() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        real = session.real
        real_ranking = real.ranking()
        async with app.run_test() as pilot:
            await choose(pilot, "demo")

            screen = app.screen
            assert isinstance(screen, MainMenuScreen)
            assert app.demo and app.controller is not real
            assert "Wyłącz tryb demo" in item_text(screen, "leave_demo")
            assert "TRYB DEMO" in str(screen.query_one("#brand").content)
            assert app.has_class("-demo")

            await choose(pilot, "leave_demo")

            assert not app.demo and app.controller is real
            assert real.ranking() == real_ranking  # nothing the demo did leaked back
            assert "Tryb demo" in item_text(screen, "demo")
            assert "TRYB DEMO" not in str(screen.query_one("#brand").content)
            assert not app.has_class("-demo")
        repository.close()

    run(scenario)


def test_the_demo_tints_every_screen() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            assert app.screen.styles.border_top[0] == ""  # not in demo: plain

            await choose(pilot, "demo")
            assert app.screen.styles.border_top[0] == "tall"

            await choose(pilot, "settings")
            assert isinstance(app.screen, SettingsScreen)
            assert app.screen.styles.border_top[0] == "tall"
        repository.close()

    run(scenario)


def test_the_demo_flag_starts_in_demo_mode() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        session.enter_demo()  # what ``--demo`` does before the app starts
        app = TyperApp(session)
        async with app.run_test():
            screen = app.screen
            assert isinstance(screen, MainMenuScreen)
            assert app.demo and app.has_class("-demo")
            assert "TRYB DEMO" in str(screen.query_one("#brand").content)
            assert "Wyłącz tryb demo" in item_text(screen, "leave_demo")
        repository.close()

    run(scenario)


def test_the_demo_arguments_are_parsed() -> None:
    from typerapp_tui.__main__ import parse_args

    assert parse_args(["--demo"]).demo is True
    assert parse_args([]).demo is False


def test_typing_in_the_demo_does_not_touch_the_real_predictions() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        before = len(repository.predictions())
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            await pilot.press("2", "1")
            await pilot.pause()

            assert len(app.controller.repository.predictions()) > 0
            assert len(repository.predictions()) == before
        repository.close()

    run(scenario)


def test_the_demo_opens_on_a_matchday_that_can_be_predicted() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")

            rows = list(app.screen.query(MatchRow))
            assert len(rows) == 5
            assert all(row.editable for row in rows)
        repository.close()

    run(scenario)


def test_the_simulation_key_is_hidden_outside_the_demo() -> None:
    async def scenario() -> None:
        repository, app = build()
        async with app.run_test() as pilot:
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, MatchdayScreen)
            assert app.screen.check_action("simulate", ()) is False

            await pilot.press("r")
            await pilot.pause()
            assert all(
                match.status is MatchStatus.SCHEDULED
                for match in app.controller.matches(app.screen.matchday_id)
            )
        repository.close()

    run(scenario)


def play_matchday(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the simulation fast enough for a test, without changing what it does."""
    monkeypatch.setattr("typerapp_tui.screens.matchday.SIMULATION_STEP", 0.03)


async def wait_until_played(pilot, matchday_id: int) -> None:
    for _ in range(80):
        await pilot.pause(0.05)
        matches = pilot.app.controller.matches(matchday_id)
        if all(match.is_settled for match in matches):
            return
    raise AssertionError("the simulation did not finish")


def test_the_simulation_plays_the_matchday_out(monkeypatch: pytest.MonkeyPatch) -> None:
    play_matchday(monkeypatch)

    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            assert isinstance(screen, MatchdayScreen)
            assert screen.check_action("simulate", ()) is True
            before = [(e.player_id, e.points) for e in app.controller.ranking()]

            await pilot.press("r")
            await wait_until_played(pilot, screen.matchday_id)
            await pilot.pause()

            rows = list(screen.query(MatchRow))
            assert all(not row.editable for row in rows)
            assert all(row.match.is_settled for row in rows)
            assert [(e.player_id, e.points) for e in app.controller.ranking()] != before
        repository.close()

    run(scenario)


def test_the_simulation_does_not_start_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    play_matchday(monkeypatch)

    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            assert isinstance(screen, MatchdayScreen)

            await pilot.press("r", "r", "r")
            await wait_until_played(pilot, screen.matchday_id)
            await pilot.pause()
            await pilot.press("r")  # nothing left to play
            await pilot.pause()

            assert screen._simulating == []
        repository.close()

    run(scenario)


def test_the_ranking_shows_what_moved_while_you_were_elsewhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    play_matchday(monkeypatch)

    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "ranking")  # look at the table once...
            assert all(row.delta == 0 for row in app.screen.query(RankingRow))
            await pilot.press("escape")
            await pilot.pause()

            await choose(pilot, "matchday")  # ...play the matchday out...
            screen = app.screen
            await pilot.press("r")
            await wait_until_played(pilot, screen.matchday_id)
            await pilot.press("escape")
            await pilot.pause()

            await choose(pilot, "ranking")  # ...and the table remembers where it was
            rows = list(app.screen.query(RankingRow))
            assert any(row.delta != 0 for row in rows)
            assert sorted(row.entry.position for row in rows)[0] == 1
        repository.close()

    run(scenario)


def test_the_ranking_starts_over_from_the_demo_standings() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            real_positions = {e.player_id: e.position for e in app.controller.ranking()}
            assert app.ranking_positions == {None: real_positions}

            await choose(pilot, "demo")

            demo_positions = {e.player_id: e.position for e in app.controller.ranking()}
            assert app.ranking_positions == {None: demo_positions}  # not the real game's

            await choose(pilot, "leave_demo")
            assert app.ranking_positions == {None: real_positions}
        repository.close()

    run(scenario)


def test_the_first_look_at_the_ranking_after_a_simulation_shows_movement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The path a demo takes: switch it on, type, play the matchday, open the table. There is
    # no earlier visit to the ranking to compare with, so the baseline has to come from the
    # moment the demo started.
    play_matchday(monkeypatch)

    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            await pilot.press("r")
            await wait_until_played(pilot, screen.matchday_id)
            await pilot.press("escape")
            await pilot.pause()

            await choose(pilot, "ranking")

            assert any(row.delta != 0 for row in app.screen.query(RankingRow))
        repository.close()

    run(scenario)


def test_a_played_matchday_is_no_longer_called_open(monkeypatch: pytest.MonkeyPatch) -> None:
    play_matchday(monkeypatch)

    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            assert "zamknięcie typowania za" in str(screen.query_one("#matchday-countdown").content)

            await pilot.press("r")
            await wait_until_played(pilot, screen.matchday_id)
            screen._refresh_countdown()  # it also ticks on its own once a second

            assert "zamknięte" in str(screen.query_one("#matchday-countdown").content)
            await pilot.press("escape")
            await pilot.pause()
            assert "zamknięta" in str(app.screen._labels["matchday"].content)
        repository.close()

    run(scenario)


def test_syncing_in_the_demo_explains_itself() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")

            assert not app.controller.can_sync()
            assert "demo" in why_cannot_sync(app.controller, demo=app.demo)
        repository.close()

    run(scenario)


def test_the_settings_hide_the_league_keys_in_the_demo() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "settings")
            assert app.screen.check_action("pick_league", ()) is True
            assert app.screen.check_action("remove_league_data", ()) is True
            await pilot.press("escape")
            await pilot.pause()

            await choose(pilot, "demo")
            await choose(pilot, "settings")

            assert app.screen.check_action("pick_league", ()) is False
            assert app.screen.check_action("remove_league_data", ()) is False
            assert "tryb demo" in str(app.screen.query_one("#settings-source").content)
        repository.close()

    run(scenario)


def test_the_ranking_lists_every_matchday_of_the_season() -> None:
    async def scenario() -> None:
        season = {
            number: [fetched(f"Home {number}", f"Away {number}", external_id=str(number))]
            for number in range(1, 39)
        }
        repository, app = build(demo=False, provider=FakeProvider(season))
        app.controller.add_player("Kuba")  # the data is there before the app starts
        app.controller.set_league("Premier League", "2026/27")
        app.controller.sync()
        async with app.run_test() as pilot:
            await choose(pilot, "ranking")

            screen = app.screen
            assert isinstance(screen, RankingScreen)
            assert len(screen._scopes) == 39  # the overall table plus all 38 matchdays
            assert "1/39" in str(screen.query_one("#ranking-title").content)

            await pilot.press("left")  # wraps to the last one, the 38th matchday
            await pilot.pause()
            assert "kolejka 38" in str(screen.query_one("#ranking-title").content)
        repository.close()

    run(scenario)


# ---------------------------------------------------- the menu follows the game


def two_leagues_app() -> tuple[Repository, TyperApp]:
    """Kuba has points in Serie A and none in Ligue 1, which is where the menu has to differ."""
    repository = Repository()
    controller = TyperController(repository, EventBus())
    kuba = controller.add_player("Kuba")
    season = season_for(utc_now())
    played = utc_now() - timedelta(days=3)

    day = repository.upsert_matchday(Matchday(league="Serie A", season=season, number=9))
    match = repository.upsert_matches(
        [
            Match(
                matchday_id=day.id,  # type: ignore[arg-type]
                home_team="Roma",
                away_team="Lazio",
                kickoff=played,
                status=MatchStatus.FINISHED,
                score=Score(2, 1),
                external_id="serie-a-1",
            )
        ]
    )[0]
    repository.save_prediction(
        Prediction(player_id=kuba.id, match_id=match.id, home_goals=2, away_goals=1)  # type: ignore[arg-type]
    )
    other = repository.upsert_matchday(Matchday(league="Ligue 1", season=season, number=9))
    repository.upsert_matches(
        [
            Match(
                matchday_id=other.id,  # type: ignore[arg-type]
                home_team="Lens",
                away_team="Nice",
                kickoff=played,
                status=MatchStatus.FINISHED,
                score=Score(0, 0),
                external_id="ligue-1-1",
            )
        ]
    )
    controller.set_league("Serie A", season)
    return repository, TyperApp(controller)


def test_the_menu_ranking_follows_the_league_that_is_active() -> None:
    async def scenario() -> None:
        repository, app = two_leagues_app()
        async with app.run_test() as pilot:
            screen = app.screen
            assert isinstance(screen, MainMenuScreen)
            points = app.controller.ranking()[0].points
            assert points > 0
            assert f"{points} pkt" in item_text(screen, "ranking")

            # What the settings do when another league is picked.
            app.controller.set_league("Ligue 1", season_for(utc_now()))
            await pilot.pause()
            assert "0 pkt" in item_text(screen, "ranking")  # not the Serie A numbers

            app.controller.set_league("Serie A", season_for(utc_now()))
            await pilot.pause()
            assert f"{points} pkt" in item_text(screen, "ranking")
        repository.close()

    run(scenario)


def test_the_menu_header_names_the_league_that_is_active() -> None:
    async def scenario() -> None:
        repository, app = two_leagues_app()
        async with app.run_test() as pilot:
            assert "Serie A" in str(app.screen.query_one("#brand").content)

            app.controller.set_league("Ligue 1", season_for(utc_now()))
            await pilot.pause()

            assert "Ligue 1" in str(app.screen.query_one("#brand").content)
        repository.close()

    run(scenario)


def test_the_menu_is_fresh_when_you_come_back_to_it() -> None:
    async def scenario() -> None:
        repository, app = two_leagues_app()
        async with app.run_test() as pilot:
            await choose(pilot, "settings")
            # A change made while the menu is covered by another screen.
            app.controller.set_league("Ligue 1", season_for(utc_now()))

            await pilot.press("escape")
            await pilot.pause()

            assert isinstance(app.screen, MainMenuScreen)
            assert "0 pkt" in item_text(app.screen, "ranking")
            assert "Ligue 1" in str(app.screen.query_one("#brand").content)
        repository.close()

    run(scenario)


# --------------------------------------------- what a finished matchday offers


def notices(app: TyperApp) -> list[str]:
    return [notification.message for notification in app._notifications]


async def open_played_matchday(pilot) -> MatchdayScreen:
    """The matchday screen on the demo's played matchday, reached with the arrow keys."""
    if isinstance(pilot.app.screen, MainMenuScreen):
        await choose(pilot, "matchday")
    await pilot.press("[")  # the one before the open matchday
    await pilot.pause()
    screen = pilot.app.screen
    assert isinstance(screen, MatchdayScreen)
    assert pilot.app.controller.is_finished(screen.matchday_id)
    return screen


def test_a_finished_matchday_hides_the_keys_that_do_nothing() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")  # R is only there in the demo, so the demo shows it off
            await choose(pilot, "matchday")
            open_day = app.screen
            assert isinstance(open_day, MatchdayScreen)
            for action in ("enter_result", "joker", "simulate"):
                assert open_day.check_action(action, ()) is True, action

            finished = await open_played_matchday(pilot)

            for action in ("enter_result", "joker", "simulate"):
                assert finished.check_action(action, ()) is False, action
        repository.close()

    run(scenario)


def test_the_result_dialog_does_not_open_on_a_finished_matchday() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            screen = await open_played_matchday(pilot)

            await pilot.press("w")
            await pilot.pause()

            assert app.screen is screen  # no dialog on top of it
        repository.close()

    run(scenario)


def test_typing_into_a_finished_matchday_says_why_nothing_happens() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            screen = await open_played_matchday(pilot)
            row = screen.query(MatchRow).first()
            row.focus()
            await pilot.pause()

            await pilot.press("2")
            await pilot.pause()

            assert any("zakończona" in text for text in notices(app))
            assert (
                row.home == app.controller.predictions(screen.matchday_id)[row.match_id].home_goals
            )
        repository.close()

    run(scenario)


def test_the_notice_is_not_repeated_for_every_key_pressed() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            screen = await open_played_matchday(pilot)
            screen.query(MatchRow).first().focus()
            await pilot.pause()

            await pilot.press("1", "2", "3", "4")
            await pilot.pause()

            assert sum("zakończona" in text for text in notices(app)) == 1
        repository.close()

    run(scenario)


def test_the_hint_line_describes_what_the_matchday_offers() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "matchday")
            open_hints = str(app.screen.query_one("#hints").content)
            assert "0-9 wynik" in open_hints

            finished = await open_played_matchday(pilot)
            finished_hints = str(finished.query_one("#hints").content)

            assert "kolejka zakończona" in finished_hints
            assert "0-9" not in finished_hints  # no longer advertised
        repository.close()

    run(scenario)


def test_passing_the_deadline_takes_the_joker_away_but_keeps_the_result_key() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "matchday")
            screen = app.screen
            assert isinstance(screen, MatchdayScreen)
            assert screen.check_action("joker", ()) is True

            deadline = app.controller.deadline(screen.matchday_id)
            app.controller.clock = lambda: deadline + timedelta(minutes=10)
            screen._refresh_countdown()  # it ticks on its own once a second

            assert screen.check_action("joker", ()) is False  # nothing can be predicted now
            assert screen.check_action("enter_result", ()) is True  # but results can come in
            assert "typowanie zamknięte" in str(screen.query_one("#hints").content)
        repository.close()

    run(scenario)


def test_somebody_elses_predictions_have_no_joker_key() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "ranking")
            await pilot.press("enter")  # the leader's profile, who is not the active player
            await pilot.pause()
            await pilot.press("enter")  # a matchday of theirs
            await pilot.pause()

            screen = app.screen
            assert isinstance(screen, MatchdayScreen)
            assert not screen.is_own_matchday
            assert screen.check_action("joker", ()) is False
            assert "typy innego gracza" in str(screen.query_one("#hints").content)
        repository.close()

    run(scenario)


def test_the_simulation_key_goes_away_once_the_matchday_is_played(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    play_matchday(monkeypatch)

    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            assert isinstance(screen, MatchdayScreen)
            assert screen.check_action("simulate", ()) is True

            await pilot.press("r")
            await wait_until_played(pilot, screen.matchday_id)
            await pilot.pause()

            assert screen.check_action("simulate", ()) is False
            assert "kolejka zakończona" in str(screen.query_one("#hints").content)
        repository.close()

    run(scenario)


def test_the_simulation_finishes_however_many_timer_ticks_arrive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A timer told to fire N times loses a tick when the event loop is busy, which used to leave
    # a match unplayed and R refusing to start again. The simulation is over when the list of
    # matches is empty, and it is the steps that decide that, not the clock.
    monkeypatch.setattr("typerapp_tui.screens.matchday.SIMULATION_STEP", 600.0)

    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            assert isinstance(screen, MatchdayScreen)

            await pilot.press("r")
            assert len(screen._simulating) == 5 and screen._simulation_timer is not None

            for _ in range(3):  # the clock delivered fewer ticks than there are matches...
                screen._simulation_step()
            assert len(screen._simulating) == 2 and screen._simulation_timer is not None

            await pilot.press("r")  # ...and a second R does not start a second simulation
            assert len(screen._simulating) == 2

            for _ in range(2):  # ...the rest arrive later
                screen._simulation_step()
            assert screen._simulating == [] and screen._simulation_timer is None
            assert app.controller.is_finished(screen.matchday_id)
        repository.close()

    run(scenario)


# --------------------------------------------------------- match statuses and colours


def row_text(row: MatchRow) -> str:
    """What a row shows, as plain text."""
    return row.render().plain


def test_every_match_shows_its_status() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            rows = list(app.screen.query(MatchRow))
            assert len(rows) == 5
            assert all("zaplanowany" in row_text(row) for row in rows)

            await pilot.press("[")  # the matchday that was already played
            await pilot.pause()
            played = list(app.screen.query(MatchRow))
            assert all("zakończony" in row_text(row) for row in played)
            assert all(str(row.match.score) in row_text(row) for row in played)
        repository.close()

    run(scenario)


def test_a_status_that_changes_is_shown_at_once() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            first, second, third = list(screen.query(MatchRow))[:3]

            app.controller.enter_result(first.match_id, None, MatchStatus.LIVE)
            app.controller.enter_result(second.match_id, None, MatchStatus.POSTPONED)
            app.controller.enter_result(third.match_id, None, MatchStatus.CANCELLED)
            await pilot.pause()

            assert "trwa" in row_text(first)
            assert "przełożony" in row_text(second)
            assert "odwołany" in row_text(third)
            assert "zaplanowany" not in row_text(first)  # the old label is gone, not appended to
        repository.close()

    run(scenario)


def test_statuses_share_a_column_so_the_rows_line_up() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            rows = list(screen.query(MatchRow))
            app.controller.enter_result(rows[0].match_id, None, MatchStatus.LIVE)
            app.controller.enter_result(rows[1].match_id, None, MatchStatus.CANCELLED)
            await pilot.pause()

            starts = {
                row_text(row).index(label)
                for row, label in zip(rows[:3], ("trwa", "odwołany", "zaplanowany"), strict=True)
            }
            assert len(starts) == 1  # whatever the word, it starts in the same column
        repository.close()

    run(scenario)


def test_closed_predictions_are_shown_in_red() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            countdown = screen.query_one("#matchday-countdown")
            assert not countdown.has_class("-closed")
            assert countdown.styles.color != Color.parse("#e06c6c")

            deadline = app.controller.deadline(screen.matchday_id)
            app.controller.clock = lambda: deadline + timedelta(minutes=1)
            screen._refresh_countdown()

            assert "typowanie zamknięte" in str(countdown.content)
            assert countdown.has_class("-closed")
            assert not countdown.has_class("-soon") and not countdown.has_class("-urgent")
            assert countdown.styles.color == Color.parse("#e06c6c")
        repository.close()

    run(scenario)


def test_a_finished_matchday_is_closed_in_red_too() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            await pilot.press("[")
            await pilot.pause()

            countdown = app.screen.query_one("#matchday-countdown")

            assert "typowanie zamknięte" in str(countdown.content)
            assert countdown.has_class("-closed")
        repository.close()

    run(scenario)


def test_the_red_goes_away_when_predictions_are_open_again() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            await choose(pilot, "matchday")
            screen = app.screen
            countdown = screen.query_one("#matchday-countdown")
            await pilot.press("[")  # a finished one: red
            await pilot.pause()
            assert countdown.has_class("-closed")

            await pilot.press("]")  # and back to the open one
            await pilot.pause()

            assert not countdown.has_class("-closed")
            assert "zamknięcie typowania za" in str(countdown.content)
        repository.close()

    run(scenario)


def test_the_demo_has_no_sync_key_anywhere() -> None:
    async def scenario() -> None:
        repository, session = build_session()
        app = TyperApp(session)
        async with app.run_test() as pilot:
            menu = app.screen
            assert isinstance(menu, MainMenuScreen)
            assert menu.check_action("sync", ()) is True  # your own data can be fetched

            await choose(pilot, "demo")
            assert menu.check_action("sync", ()) is False

            await choose(pilot, "matchday")
            assert isinstance(app.screen, MatchdayScreen)
            assert app.screen.check_action("sync", ()) is False

            await pilot.press("escape")
            await pilot.pause()
            await choose(pilot, "leave_demo")  # and the key is back
            assert menu.check_action("sync", ()) is True
        repository.close()

    run(scenario)


def test_pressing_s_in_the_demo_does_nothing() -> None:
    async def scenario() -> None:
        provider = FakeProvider()
        repository, session = build_session()
        session.real.provider = provider
        app = TyperApp(session)
        async with app.run_test() as pilot:
            await choose(pilot, "demo")
            provider.asked.clear()
            before = notices(app)  # the toast about the demo being on is already there

            await pilot.press("s")
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert provider.asked == []  # nothing was asked of the real source either
            assert notices(app) == before  # and the key said nothing
        repository.close()

    run(scenario)
