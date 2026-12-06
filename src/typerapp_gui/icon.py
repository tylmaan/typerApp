"""The application icon, drawn in code so there is no image file to keep next to it."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

from typerapp_gui.theme import PALETTE

SIZES = (16, 24, 32, 48, 64, 128, 256)


def _ball(size: int) -> QPixmap:
    """A football in the colours of the theme: a green disc with a dark pentagon in the middle."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    centre = QPointF(size / 2, size / 2)
    radius = size * 0.46
    dark = QColor(PALETTE.background)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(PALETTE.accent))
    painter.drawEllipse(centre, radius, radius)

    inner = radius * 0.42
    corners = [
        QPointF(
            centre.x() + inner * math.cos(math.radians(-90 + 72 * i)),
            centre.y() + inner * math.sin(math.radians(-90 + 72 * i)),
        )
        for i in range(5)
    ]
    painter.setPen(
        QPen(dark, max(1.0, size * 0.04), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    )
    for corner in corners:
        direction = QPointF(corner.x() - centre.x(), corner.y() - centre.y())
        length = math.hypot(direction.x(), direction.y())
        edge = QPointF(
            centre.x() + direction.x() / length * radius * 0.96,
            centre.y() + direction.y() / length * radius * 0.96,
        )
        painter.drawLine(corner, edge)
    painter.setBrush(dark)
    painter.drawPolygon(QPolygonF(corners))

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(PALETTE.accent_dim), max(1.0, size * 0.05)))
    painter.drawEllipse(centre, radius, radius)
    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in SIZES:
        icon.addPixmap(_ball(size))
    return icon
