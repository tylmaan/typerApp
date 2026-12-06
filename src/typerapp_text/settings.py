"""What the settings screen offers, so both interfaces offer exactly the same.

Which numbers can be changed, in what order, within what limits, which leagues can be picked,
and how deleting a league's data is put to the player: none of it depends on how a screen is
drawn, so it lives here once instead of twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from typerapp_core.controller import TyperController, season_for
from typerapp_core.demo import LEAGUE as DEMO_LEAGUE
from typerapp_core.demo import PLAYER_NAMES as DEMO_PLAYERS
from typerapp_core.providers.api import COMPETITIONS


@dataclass(frozen=True, slots=True)
class SettingField:
    """One number of the scoring rules: what it is called and what it may be set to."""

    key: str
    label: str
    minimum: int
    maximum: int
    suffix: str = ""
    hint: str = ""


SCORING: tuple[SettingField, ...] = (
    SettingField("exact_score", "dokładny wynik", 0, 99, "pkt"),
    SettingField("goal_difference", "trafiona różnica bramek", 0, 99, "pkt"),
    SettingField("correct_outcome", "trafione rozstrzygnięcie", 0, 99, "pkt"),
    SettingField("both_teams_scored", "oba zespoły strzelą", 0, 99, "pkt", "0 wyłącza"),
    SettingField("total_goals", "łączna liczba goli", 0, 99, "pkt", "0 wyłącza"),
    SettingField("matchday_sweep", "cała kolejka trafiona", 0, 99, "pkt", "0 wyłącza"),
)

JOKER: tuple[SettingField, ...] = (
    SettingField("joker_multiplier", "mnożnik punktów", 1, 9, "×", "mnoży bazę i dodatki"),
    SettingField("jokers_per_matchday", "jokery na kolejkę", 0, 9, "", "0 wyłącza jokera"),
)

DEADLINE: tuple[SettingField, ...] = (
    SettingField("prediction_deadline_minutes", "zamknięcie przed 1. meczem", 0, 1440, "min"),
)

#: The sections that hold numbers, as ``(title, fields)``, in the order they are shown.
SECTIONS: tuple[tuple[str, tuple[SettingField, ...]], ...] = (
    ("Punktacja", SCORING),
    ("Joker", JOKER),
    ("Typowanie", DEADLINE),
)

DEMO_NOTE = "świeże dane w pamięci, nic nie jest zapisywane"


@dataclass(frozen=True, slots=True)
class LeagueOption:
    league: str
    season: str

    @property
    def key(self) -> str:
        return f"{self.league}|{self.season}"


def league_options(controller: TyperController) -> list[LeagueOption]:
    """Every competition the app offers, in its own order, each with the seasons to pick from.

    A league already in the database is listed under the season it was stored for, so the player
    can go back to it. The current season is always offered too, which is how a league is
    started, and how one is carried on into a new season. Anything stored under a name that is
    not one of :data:`COMPETITIONS` (a league picked in an earlier version) is not offered any
    more.
    """
    current = season_for(controller.now())
    stored: dict[str, set[str]] = {}
    for league, season in controller.known_leagues():
        stored.setdefault(league, set()).add(season)

    return [
        LeagueOption(name, season)
        for _, name in COMPETITIONS
        for season in sorted(stored.get(name, set()) | {current})
    ]


class SourceSummary(NamedTuple):
    league: str
    source: str
    last_sync: str


def source_summary(controller: TyperController) -> SourceSummary:
    """Where the results of the active league come from, and when they were last fetched."""
    league = controller.league()
    last = controller.last_sync()
    return SourceSummary(
        league=f"{league[0]} {league[1]}" if league else "nie wybrano ligi",
        source=controller.provider.name if controller.can_sync() else "ręcznie wpisywane",
        last_sync=f"ostatnio {last.astimezone():%d.%m %H:%M}" if last else "jeszcze nie pobierano",
    )


def remove_data_question(league: str, season: str) -> str:
    """What the player is asked before the data of a league is deleted."""
    if league == DEMO_LEAGUE:
        return (
            f"Usunąć dane demo: ligę {DEMO_LEAGUE} oraz graczy "
            f"{', '.join(DEMO_PLAYERS)} razem z ich typami?"
        )
    return f"Usunąć dane ligi {league} {season}: kolejki, mecze i wszystkie typy?"


def removal_message(league: str, matchdays: int, players: int = 0) -> str:
    """What the player is told once the data is gone."""
    if league == DEMO_LEAGUE:
        return f"Usunięto kolejki demo: {matchdays}, graczy: {players}"
    return f"Usunięto kolejki ligi {league}: {matchdays}"
