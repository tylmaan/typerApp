"""The players of the game, one per line, with a mark on the one at the keyboard."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QWidget

from typerapp_core.models import Player

ROW_HEIGHT = 34


class PlayerList(QListWidget):
    #: Up was pressed on the first player, so the cursor should go back where it came from.
    leave_up = Signal()
    #: The cursor came into the list, so a page that scrolls can show it.
    focused = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("playerList")
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def load(self, players: list[Player], active_id: int | None) -> None:
        """Show these players, keeping the cursor on whoever it was on, if they are still here."""
        keep = self.selected_id()
        self.clear()
        for player in players:
            mark = "▸ " if player.id == active_id else "  "
            item = QListWidgetItem(f"{mark}{player.name}")
            item.setData(Qt.ItemDataRole.UserRole, player.id)
            self.addItem(item)
        rows = [self.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.count())]
        if keep in rows:
            self.setCurrentRow(rows.index(keep))
        self.setFixedHeight(max(self.count(), 1) * ROW_HEIGHT + 8)

    def selected_id(self) -> int | None:
        item = self.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    @property
    def names(self) -> list[str]:
        return [self.item(i).text().strip().removeprefix("▸").strip() for i in range(self.count())]

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.focused.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Up and self.currentRow() <= 0 and not event.modifiers():
            self.leave_up.emit()
            event.accept()
            return
        super().keyPressEvent(event)
