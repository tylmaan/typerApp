"""Small animations that are used all over the interface.

Each one starts, runs and cleans up after itself, so a widget is never left with a graphics
effect it no longer needs: an effect keeps a widget rendering through an offscreen buffer, which
costs more than the animation was worth once it has finished.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

#: How long a page takes to fade in. Short enough to feel instant, long enough to be seen.
FADE_MS = 160


def fade_in(widget: QWidget, duration: int = FADE_MS) -> QPropertyAnimation:
    """Bring a widget in from transparent. Returns the animation, which deletes itself."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)

    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.finished.connect(lambda: widget.setGraphicsEffect(None))
    animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation


def fade_out(
    widget: QWidget, then: Callable[[], object] | None = None, duration: int = FADE_MS
) -> QPropertyAnimation:
    """Let a widget fade away, and call ``then`` once it is gone, which is where it is removed."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(1.0)
    widget.setGraphicsEffect(effect)

    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration)
    animation.setStartValue(1.0)
    animation.setEndValue(0.0)
    animation.setEasingCurve(QEasingCurve.Type.InCubic)
    if then is not None:
        animation.finished.connect(then)
    animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation


def fade_window(window: QWidget, duration: int = FADE_MS) -> QPropertyAnimation:
    """Bring a window of its own, such as a dialog, in from transparent.

    A top-level window cannot take a graphics effect, so this fades the window itself.
    """
    window.setWindowOpacity(0.0)
    animation = QPropertyAnimation(window, b"windowOpacity", window)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation


def pulse(widget: QWidget, low: float = 0.4, period: int = 1000) -> QPropertyAnimation:
    """Make a widget breathe, for something that must not be overlooked. Runs until stopped.

    Stored on the widget, so a second call does not stack a second animation on the first.
    """
    existing = getattr(widget, "_pulse", None)
    if existing is not None:
        return existing

    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(period)
    animation.setKeyValueAt(0.0, 1.0)
    animation.setKeyValueAt(0.5, low)
    animation.setKeyValueAt(1.0, 1.0)
    animation.setEasingCurve(QEasingCurve.Type.InOutSine)
    animation.setLoopCount(-1)
    animation.start()
    widget._pulse = animation  # type: ignore[attr-defined]
    return animation


def stop_pulse(widget: QWidget) -> None:
    """Stop the breathing and give the widget back its plain rendering."""
    animation = getattr(widget, "_pulse", None)
    if animation is None:
        return
    animation.stop()
    widget._pulse = None  # type: ignore[attr-defined]
    widget.setGraphicsEffect(None)
