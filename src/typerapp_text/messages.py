"""What the player is told when the core refuses something.

The core raises exceptions with English messages meant for a developer. Each interface turns
them into Polish sentences through these functions, so the wording lives in one place.
"""

from __future__ import annotations

from typerapp_core.providers.base import (
    CompetitionUnavailable,
    MissingApiKey,
    ProviderError,
    RateLimited,
)
from typerapp_core.scoring import JokerLimitError, PredictionClosedError, PredictionError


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
