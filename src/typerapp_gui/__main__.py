"""Entry point: builds the core, hands it to the window and starts the interface.

The same wiring as the terminal version, because the core is the same: with a key in the
environment or in ``.env`` the app talks to football-data.org, and without one it falls back to
results typed in by hand. ``--demo`` starts in demo mode, with fresh sample data in memory.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

from typerapp_core.config import football_data_api_key
from typerapp_core.controller import TyperController
from typerapp_core.events import EventBus
from typerapp_core.providers.api import ApiResultsProvider
from typerapp_core.providers.base import ResultsProvider
from typerapp_core.providers.manual import ManualResultsProvider
from typerapp_core.repository import Repository
from typerapp_core.session import Session
from typerapp_gui.icon import app_icon
from typerapp_gui.theme import apply_theme
from typerapp_gui.window import TyperWindow


def build_provider() -> ResultsProvider:
    key = football_data_api_key()
    return ApiResultsProvider(key) if key else ManualResultsProvider()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="typerapp_gui", description="typerApp, graphical UI")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="start in demo mode: fresh sample data in memory, nothing is saved",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    app = QApplication(sys.argv[:1])
    apply_theme(app)
    app.setWindowIcon(app_icon())
    with Repository.open_default() as repository:
        controller = TyperController(repository, EventBus(), provider=build_provider())
        session = Session(controller)
        if args.demo:
            session.enter_demo()
        window = TyperWindow(session)
        window.show()
        window.sync_on_start()  # quietly, unless something changed
        return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
