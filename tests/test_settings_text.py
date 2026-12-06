"""What the settings offer, shared by the terminal and the window."""

from dataclasses import fields
from datetime import UTC, datetime

import pytest

from typerapp_core.controller import TyperController, season_for
from typerapp_core.demo import LEAGUE as DEMO_LEAGUE
from typerapp_core.demo import PLAYER_NAMES, seed_demo_data
from typerapp_core.events import EventBus
from typerapp_core.models import Matchday, ScoringRules
from typerapp_core.providers.api import COMPETITIONS
from typerapp_core.repository import Repository
from typerapp_text.settings import (
    SECTIONS,
    league_options,
    removal_message,
    remove_data_question,
    source_summary,
)


@pytest.fixture
def controller():
    with Repository() as repo:
        yield TyperController(repo, EventBus(), clock=lambda: datetime(2026, 11, 7, tzinfo=UTC))


def test_every_rule_can_be_set_from_the_settings() -> None:
    offered = {setting.key for _, group in SECTIONS for setting in group}

    assert offered == {field.name for field in fields(ScoringRules)}


def test_every_limit_is_one_the_rules_accept() -> None:
    for _, group in SECTIONS:
        for setting in group:
            for value in (setting.minimum, setting.maximum):
                ScoringRules(**{setting.key: value})  # does not raise


def test_a_value_under_the_minimum_is_one_the_rules_refuse() -> None:
    for _, group in SECTIONS:
        for setting in group:
            if setting.minimum > 0:
                with pytest.raises(ValueError):
                    ScoringRules(**{setting.key: setting.minimum - 1})


def test_the_leagues_on_offer_are_the_competitions_in_the_current_season(controller) -> None:
    options = league_options(controller)

    assert [option.league for option in options] == [name for _, name in COMPETITIONS]
    assert {option.season for option in options} == {season_for(controller.now())}


def test_a_stored_season_is_offered_next_to_the_current_one(controller) -> None:
    name = COMPETITIONS[1][1]
    controller.repository.upsert_matchday(Matchday(league=name, season="2024/25", number=1))

    options = [option for option in league_options(controller) if option.league == name]

    assert [option.season for option in options] == ["2024/25", season_for(controller.now())]
    assert options[0].key == f"{name}|2024/25"


def test_a_league_that_is_not_a_competition_is_not_offered(controller) -> None:
    controller.repository.upsert_matchday(Matchday(league="Stara liga", season="2020/21", number=1))

    assert "Stara liga" not in [option.league for option in league_options(controller)]


def test_the_source_is_typed_by_hand_when_nothing_is_online(controller) -> None:
    seed_demo_data(controller.repository, now=controller.now())

    summary = source_summary(controller)

    assert summary.league == f"{DEMO_LEAGUE} {season_for(controller.now())}"
    assert summary.source == "ręcznie wpisywane"
    assert summary.last_sync == "jeszcze nie pobierano"


def test_without_a_league_the_summary_says_none_was_chosen(controller) -> None:
    assert source_summary(controller).league == "nie wybrano ligi"


def test_the_demo_league_is_removed_together_with_its_players() -> None:
    question = remove_data_question(DEMO_LEAGUE, "2026/27")

    assert DEMO_LEAGUE in question
    assert all(name in question for name in PLAYER_NAMES)
    assert removal_message(DEMO_LEAGUE, 2, 5) == "Usunięto kolejki demo: 2, graczy: 5"


def test_a_real_league_loses_its_matchdays_only() -> None:
    assert remove_data_question("Serie A", "2026/27") == (
        "Usunąć dane ligi Serie A 2026/27: kolejki, mecze i wszystkie typy?"
    )
    assert removal_message("Serie A", 38) == "Usunięto kolejki ligi Serie A: 38"
