"""The only place that knows the core runs on a different thread than the interface.

The same job the terminal version's bridge does, with a Qt signal instead of
``call_from_thread``. A screen subscribes through the bridge, and an event published by a worker
thread is handed to the GUI thread as a queued signal, so a handler never touches a widget from
the wrong thread. The core has no idea this exists.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from typerapp_core.events import Event, EventBus


class EventBridge(QObject):
    #: Carries ``(handler, event)``. Emitted from another thread it is queued, because this
    #: object lives in the GUI thread, which is what turns a worker's event into a GUI call.
    _delivery = Signal(object, object)

    def __init__(self, events: EventBus, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._events = events
        self._delivery.connect(self._deliver)

    @Slot(object, object)
    def _deliver(self, handler: Callable[[Any], None], event: Event) -> None:
        handler(event)

    def subscribe[E: Event](
        self,
        event_type: type[E],
        handler: Callable[[E], None],
    ) -> Callable[[], None]:
        """Forward events of this type to the handler, always on the subscribing thread."""
        owner_thread = threading.get_ident()

        def forward(event: E) -> None:
            if threading.get_ident() == owner_thread:
                handler(event)
            else:
                self._delivery.emit(handler, event)

        return self._events.subscribe(event_type, forward)
