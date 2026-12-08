"""Keeping the cursor in sight on a page that scrolls."""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QScrollArea, QWidget

#: Pixels of the page kept in view around the widget the cursor is on.
MARGIN = 12


def reveal(scroll: QScrollArea, widget: QWidget, margin: int = MARGIN) -> None:
    """Scroll just far enough to see the whole widget, and its top edge if it is taller.

    ``QScrollArea.ensureWidgetVisible`` would do for a plain widget, but for one that has a
    cursor of its own, such as a list, it only shows the cursor and leaves the rest of the widget
    out of sight.
    """
    holder = scroll.widget()
    if holder is None or not holder.isAncestorOf(widget):
        return
    top = widget.mapTo(holder, QPoint(0, 0))
    scroll.ensureVisible(top.x(), top.y() + widget.height(), 0, margin)  # the bottom edge first,
    scroll.ensureVisible(top.x(), top.y(), 0, margin)  # so that the top edge wins if it is taller
