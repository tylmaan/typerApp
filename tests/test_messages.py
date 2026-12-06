"""What the player is told when the core refuses something, or finishes fetching results."""

from dataclasses import dataclass

import pytest

from typerapp_core.controller import TyperController
from typerapp_core.demo import seed_demo_data
from typerapp_core.events import EventBus
from typerapp_core.providers.base import (
    CompetitionUnavailable,
    MissingApiKey,
    ProviderUnavailable,
    RateLimited,
)
from typerapp_core.repository import Repository
from typerapp_core.scoring import JokerLimitError, PredictionClosedError, PredictionError
from typerapp_text.messages import (
    explain_prediction_error,
    explain_provider_error,
    sync_started,
    sync_summary,
    why_cannot_sync,
)


@dataclass
class OnlineSource:
    """A source that is online and covers only the league it was told about."""

    covers: str = "Premier League"
    name: str = "test-source"
    online: bool = True

    def supports(self, league: str) -> bool:
        return league == self.covers


@pytest.fixture
def make_controller():
    with Repository() as repo:
        seed_demo_data(repo)  # the active league is the demo one

        def build(provider=None) -> TyperController:
            return TyperController(repo, EventBus(), provider=provider)

        yield build


def test_a_closed_matchday_is_explained() -> None:
    assert "zamknięte" in explain_prediction_error(PredictionClosedError("late"))
    assert "Joker" in explain_prediction_error(JokerLimitError("two"))
    assert "Nie udało się" in explain_prediction_error(PredictionError("other"))


def test_each_way_a_fetch_fails_has_its_own_sentence() -> None:
    assert "FOOTBALL_DATA_API_KEY" in explain_provider_error(MissingApiKey("no key"))
    assert "Limit" in explain_provider_error(RateLimited("slow down"))
    assert "nie jest pobierana" in explain_provider_error(CompetitionUnavailable("plan"))
    assert explain_provider_error(ProviderUnavailable("down")).endswith("down")


def test_in_the_demo_the_player_is_pointed_at_the_keys_that_work(make_controller) -> None:
    text = why_cannot_sync(make_controller(), demo=True)

    assert "demo" in text and "(W)" in text and "(R)" in text


def test_without_a_key_the_player_is_told_where_to_put_one(make_controller) -> None:
    assert "FOOTBALL_DATA_API_KEY" in why_cannot_sync(make_controller(), demo=False)


def test_a_league_the_source_does_not_cover_is_typed_by_hand(make_controller) -> None:
    controller = make_controller(OnlineSource())  # the seeded league is the demo one

    text = why_cannot_sync(controller, demo=False)

    assert "nie ma wyników w API" in text and "W" in text


def test_without_a_league_the_player_is_sent_to_the_settings() -> None:
    with Repository() as repo:
        controller = TyperController(repo, EventBus(), provider=OnlineSource())

        assert "wybierz ligę" in why_cannot_sync(controller, demo=False)


def test_the_start_of_a_fetch_names_the_source(make_controller) -> None:
    assert sync_started(make_controller(OnlineSource())) == "Pobieram wyniki z test-source…"


@pytest.mark.parametrize(
    ("changed", "text"),
    [(0, "Brak nowych wyników"), (1, "Zaktualizowano 1 mecz"), (3, "Zaktualizowano 3 mecze")],
)
def test_a_finished_fetch_says_how_much_changed(changed: int, text: str) -> None:
    assert sync_summary(changed) == text
