"""Turning core values into the Polish text shown on screen."""

from __future__ import annotations

from datetime import datetime, timedelta

from typerapp_core.models import Match, MatchStatus

#: Monday first, matching ``datetime.weekday()``.
WEEKDAYS = ("pon", "wt", "śr", "czw", "pt", "sob", "nd")


def format_kickoff(kickoff: datetime) -> str:
    """``sob 28.10 17:45`` in the player's own timezone."""
    local = kickoff.astimezone()
    return f"{WEEKDAYS[local.weekday()]} {local:%d.%m %H:%M}"


def format_countdown(left: timedelta | None) -> str:
    """How much time is left, in as few characters as stay readable."""
    if left is None:
        return "brak terminarza"
    if left <= timedelta(0):
        return "zamknięte"
    minutes, seconds = divmod(int(left.total_seconds()), 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days} d {hours} godz"
    if hours:
        return f"{hours} godz {minutes} min"
    if minutes:
        return f"{minutes} min {seconds:02} s"
    return f"{seconds} s"


def format_score(home: int | None, away: int | None, placeholder: str = "·") -> str:
    left = placeholder if home is None else str(home)
    right = placeholder if away is None else str(away)
    return f"{left}:{right}"


#: How a match is said to be doing, in the words the player sees next to it.
STATUS_LABELS: dict[MatchStatus, str] = {
    MatchStatus.SCHEDULED: "zaplanowany",
    MatchStatus.LIVE: "trwa",
    MatchStatus.FINISHED: "zakończony",
    MatchStatus.POSTPONED: "przełożony",
    MatchStatus.CANCELLED: "odwołany",
}

#: The widest label, so a column of them lines up.
STATUS_WIDTH = max(len(label) for label in STATUS_LABELS.values())


def format_joker(match: Match) -> str:
    """Which match the joker is on, said with both teams."""
    return f"joker na meczu {match.home_team} – {match.away_team}"


def format_status(status: MatchStatus) -> str:
    return STATUS_LABELS[status]


def plural(count: int, one: str, few: str, many: str) -> str:
    """Polish needs three forms: 1 mecz, 2 mecze, 5 meczów."""
    if count == 1:
        return f"{count} {one}"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return f"{count} {few}"
    return f"{count} {many}"


def plural_matches(count: int) -> str:
    return plural(count, "mecz", "mecze", "meczów")


def plural_predictions(count: int) -> str:
    return plural(count, "typ", "typy", "typów")


def format_decimal(value: float, places: int = 1) -> str:
    """Polish writes 9,0 rather than 9.0."""
    return f"{value:.{places}f}".replace(".", ",")
