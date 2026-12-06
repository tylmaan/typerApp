"""What the player is told when the core refuses something.

The core raises exceptions with English messages meant for a developer. Each interface turns
them into Polish sentences through these functions, so the wording lives in one place.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from typerapp_core.providers.base import (
    CompetitionUnavailable,
    MissingApiKey,
    ProviderError,
    RateLimited,
)
from typerapp_core.scoring import JokerLimitError, PredictionClosedError, PredictionError
from typerapp_text.formatting import plural_matches

if TYPE_CHECKING:
    from typerapp_core.controller import TyperController


def explain_prediction_error(error: PredictionError) -> str:
    if isinstance(error, PredictionClosedError):
        return "Typowanie tej kolejki jest już zamknięte"
    if isinstance(error, JokerLimitError):
        return "Joker w tej kolejce jest już wykorzystany"
    return "Nie udało się zapisać typu"


def explain_provider_error(error: ProviderError) -> str:
    if isinstance(error, MissingApiKey):
        return "Brak klucza API: wpisz FOOTBALL_DATA_API_KEY do pliku .env"
    if isinstance(error, RateLimited):
        return "Limit zapytań wyczerpany, spróbuj za minutę"
    if isinstance(error, CompetitionUnavailable):
        return "Ta liga nie jest pobierana z API, wybierz inną w ustawieniach"
    return f"Nie udało się pobrać wyników: {error}"


def why_cannot_sync(controller: TyperController, *, demo: bool) -> str:
    """Why nothing can be fetched right now, said in a way the player can act on."""
    if demo:
        return "W trybie demo wyniki wpisujesz sam (W) albo rozgrywasz całą kolejkę (R)"
    if not controller.provider.online:
        return "Brak klucza API: wpisz FOOTBALL_DATA_API_KEY do pliku .env"
    league = controller.league()
    if league is None:
        return "Najpierw wybierz ligę w Ustawieniach (L)"
    return f"Liga {league[0]} nie ma wyników w API — wyniki wpisujesz sam klawiszem W"


def sync_started(controller: TyperController) -> str:
    return f"Pobieram wyniki z {controller.provider.name}…"


def sync_summary(changed: int) -> str:
    """What a finished fetch is reported as."""
    return f"Zaktualizowano {plural_matches(changed)}" if changed else "Brak nowych wyników"
