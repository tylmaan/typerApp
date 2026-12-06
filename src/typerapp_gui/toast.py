"""Short messages that slide into a corner of the window and go away by themselves.

They replace the status bar: a notice that appears next to what it is about and fades when it
has been read says more than a line of text at the bottom that nobody looks at. Several can be
on screen at once, stacked upward, and a click dismisses one.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from typerapp_gui.theme import set_property
from typerapp_gui.transitions import fade_in, fade_out

#: How long a message stays, in milliseconds. A warning stays longer: it is the one to act on.
TOAST_MS = 5000
WARNING_MS = 8000

#: How long a message takes to slide into its place, in milliseconds.
SLIDE_MS = 220

MAX_TOASTS = 3
WIDTH = 380
MARGIN = 16
#: Room kept under the messages for the buttons and the hints at the bottom of a page.
MARGIN_BOTTOM = 76
GAP = 8


class Toast(QFrame):
    clicked = Signal()

    def __init__(self, text: str, kind: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.text = text
        self.kind = kind
        self.setFixedWidth(WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        set_property(self, "kind", kind)

        label = QLabel(text, self)
        label.setWordWrap(True)
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 12)
        column.addWidget(label)
        self.adjustSize()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.clicked.emit()
        event.accept()


class ToastHost(QObject):
    """Owns the messages on screen and keeps them in the corner of one widget."""

    def __init__(self, area: QWidget) -> None:
        super().__init__(area)
        self._area = area
        self._toasts: list[Toast] = []
        self._slides: dict[Toast, QPropertyAnimation] = {}
        area.installEventFilter(self)

    # ------------------------------------------------------------------- access

    @property
    def toasts(self) -> list[Toast]:
        return list(self._toasts)

    @property
    def texts(self) -> list[str]:
        return [toast.text for toast in self._toasts]

    @property
    def latest(self) -> str:
        return self._toasts[-1].text if self._toasts else ""

    # ------------------------------------------------------------------ changing

    def post(self, text: str, kind: str = "info") -> Toast:
        """Show a message. The same words twice in a row only keep the first on screen longer."""
        for toast in self._toasts:
            if toast.text == text and toast.kind == kind:
                self._arm(toast)
                return toast

        toast = Toast(text, kind, self._area)
        toast.clicked.connect(lambda t=toast: self.dismiss(t))
        self._toasts.append(toast)
        while len(self._toasts) > MAX_TOASTS:
            self._remove(self._toasts[0])
        toast.move(self._corner(toast, 0) + QPoint(0, toast.height()))  # starts a little below
        toast.show()
        toast.raise_()
        fade_in(toast, SLIDE_MS)
        self._arm(toast)
        self._restack(animate=True)
        return toast

    def dismiss(self, toast: Toast) -> None:
        """Let a message fade out, and close the gap it leaves."""
        if toast not in self._toasts:
            return
        self._toasts.remove(toast)
        self._stop_slide(toast)
        toast.setEnabled(False)  # on its way out, it takes no more clicks
        fade_out(toast, toast.deleteLater, SLIDE_MS)
        self._restack(animate=True)

    def clear(self) -> None:
        for toast in list(self._toasts):
            self._remove(toast)

    # ------------------------------------------------------------------ internals

    def _remove(self, toast: Toast) -> None:
        self._toasts.remove(toast)
        self._stop_slide(toast)
        toast.hide()
        toast.deleteLater()

    def _arm(self, toast: Toast) -> None:
        timer = getattr(toast, "_timer", None)
        if timer is None:
            timer = QTimer(toast)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda t=toast: self.dismiss(t))
            toast._timer = timer  # type: ignore[attr-defined]
        timer.start(WARNING_MS if toast.kind == "warning" else TOAST_MS)

    def _corner(self, toast: Toast, offset: int) -> QPoint:
        """Where a message sits when ``offset`` pixels of other messages are beneath it."""
        x = self._area.width() - toast.width() - MARGIN
        y = self._area.height() - toast.height() - MARGIN_BOTTOM - offset
        return QPoint(x, y)

    def _restack(self, *, animate: bool) -> None:
        offset = 0
        for toast in reversed(self._toasts):
            target = self._corner(toast, offset)
            offset += toast.height() + GAP
            self._stop_slide(toast)
            if animate and toast.isVisible() and toast.pos() != target:
                self._slide(toast, target)
            else:
                toast.move(target)

    def _slide(self, toast: Toast, target: QPoint) -> None:
        animation = QPropertyAnimation(toast, b"pos", toast)
        animation.setDuration(SLIDE_MS)
        animation.setStartValue(toast.pos())
        animation.setEndValue(target)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(lambda t=toast: self._slides.pop(t, None))
        self._slides[toast] = animation
        animation.start()

    def _stop_slide(self, toast: Toast) -> None:
        animation = self._slides.pop(toast, None)
        if animation is not None:
            animation.stop()
            animation.deleteLater()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._area and event.type() == QEvent.Type.Resize:
            self._restack(animate=False)
        return False
