"""Fetching results without freezing the window.

The request to the results source can take seconds, so it runs on a worker thread of its own. The
controller publishes its events from that thread and the bridge hands each of them over to the
window's thread; the outcome of the fetch itself comes back the same way, as a queued signal.
Nothing on the worker touches a widget.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from typerapp_core.controller import TyperController
from typerapp_core.providers.base import ProviderError
from typerapp_text.messages import explain_provider_error

log = logging.getLogger(__name__)


class _Outcome(QObject):
    """The channel the worker answers on. It lives in the window's thread."""

    finished = Signal(int)
    failed = Signal(str)


class _SyncTask(QRunnable):
    def __init__(self, controller: TyperController, force: bool, outcome: _Outcome) -> None:
        super().__init__()
        self._controller = controller
        self._force = force
        self._outcome = outcome

    def run(self) -> None:
        try:
            changed = self._controller.sync(force=self._force)
        except ProviderError as error:
            self._outcome.failed.emit(explain_provider_error(error))
        except Exception as error:  # a broken source must not take the worker down silently
            log.exception("Sync failed")
            self._outcome.failed.emit(f"Nie udało się pobrać wyników: {error}")
        else:
            self._outcome.finished.emit(changed)


class SyncRunner(QObject):
    #: A fetch ended: how many matches changed, and whether it was the quiet one at start-up.
    finished = Signal(int, bool)
    #: A fetch failed: what to tell the player.
    failed = Signal(str)
    #: A fetch started or ended, so a button can show it.
    running_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        # One thread: two fetches at once would only ask the source the same thing twice.
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._running = False
        self._quiet = False
        self._outcome: _Outcome | None = None

    @property
    def running(self) -> bool:
        return self._running

    def start(
        self, controller: TyperController, *, force: bool = True, quiet: bool = False
    ) -> bool:
        """Begin a fetch in the background. False if one is already under way."""
        if self._running:
            return False
        self._running = True
        self._quiet = quiet
        self._outcome = _Outcome(self)
        self._outcome.finished.connect(self._on_finished)
        self._outcome.failed.connect(self._on_failed)
        self.running_changed.emit(True)
        self._pool.start(_SyncTask(controller, force, self._outcome))
        return True

    def wait(self, timeout_ms: int = 10_000) -> bool:
        """Block until the worker is done, for when the window closes under a fetch."""
        return self._pool.waitForDone(timeout_ms)

    def _end(self) -> None:
        self._running = False
        if self._outcome is not None:
            self._outcome.deleteLater()
            self._outcome = None
        self.running_changed.emit(False)

    def _on_finished(self, changed: int) -> None:
        quiet = self._quiet
        self._end()
        self.finished.emit(changed, quiet)

    def _on_failed(self, message: str) -> None:
        self._end()
        self.failed.emit(message)
