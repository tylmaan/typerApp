"""Small animations that are used all over the interface.

Each one starts, runs and cleans up after itself, so a widget is never left with a graphics
effect it no longer needs: an effect keeps a widget rendering through an offscreen buffer, which
costs more than the animation was worth once it has finished.
"""

from __future__ import annotations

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
