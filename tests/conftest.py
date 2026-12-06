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


@pytest.fixture
def repository():
    """A real database that already has players and matchdays in it."""
    from typerapp_core.demo import seed_demo_data
    from typerapp_core.repository import Repository

    with Repository() as repo:
        seed_demo_data(repo)
        yield repo


@pytest.fixture
def session(repository):
    from typerapp_core.controller import TyperController
    from typerapp_core.events import EventBus
    from typerapp_core.session import Session

    return Session(TyperController(repository, EventBus()))


@pytest.fixture
def window(qtbot, qapp, session):
    """The main window, themed, shown and ready to be driven like a player would."""
    from typerapp_gui.theme import apply_theme
    from typerapp_gui.window import TyperWindow

    apply_theme(qapp)
    win = TyperWindow(session)
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    return win
