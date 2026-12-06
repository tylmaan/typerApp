"""Fixtures shared by the core tests. The builders live in ``tests/helpers.py``."""

import os

import pytest

# Qt draws into memory instead of opening windows, so the GUI tests run anywhere, a CI server
# included. It has to be set before the first Qt import, which is why it sits at the very top.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from typerapp_core.models import ScoringRules


@pytest.fixture
def rules() -> ScoringRules:
    """The default, agreed-upon rules of the game."""
    return ScoringRules()
