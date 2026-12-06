"""The surface the ranking cards sit on, and the reason they can slide.

A layout would put every card back in its slot the moment the order changed, so there is none:
the board places the cards itself, one slot each, and moves a card to a new slot with an
animation. The cards are the same widgets before and after, which is what makes the movement
visible instead of a redraw.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QSize
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QWidget

from typerapp_gui.widgets.ranking_row import ROW_HEIGHT, RankingRow

GAP = 8

#: How long a card takes to slide to its new place, in milliseconds.
SLIDE_MS = 420


class RankingBoard(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: dict[int, RankingRow] = {}
        self._order: list[int] = []
        self._slides: dict[int, QPropertyAnimation] = {}

    # ------------------------------------------------------------------- access

    @property
    def rows(self) -> dict[int, RankingRow]:
        return self._rows

    @property
    def order(self) -> list[int]:
        """The player ids in the order the cards are heading for."""
        return list(self._order)

    @property
    def sliding(self) -> bool:
        return bool(self._slides)

    def row_at(self, index: int) -> RankingRow:
        return self._rows[self._order[index]]

    def slot(self, index: int) -> QPoint:
        return QPoint(0, index * (ROW_HEIGHT + GAP))

    # ------------------------------------------------------------------ changing

    def add_row(self, row: RankingRow) -> None:
        """A new card goes to the end of the board. Where it belongs is for :meth:`arrange`."""
        row.setParent(self)
        self._rows[row.player_id] = row
        self._order.append(row.player_id)
        row.setGeometry(QRect(self.slot(len(self._order) - 1), self._size()))
        row.show()
        self._fit()

    def remove_row(self, player_id: int) -> None:
        row = self._rows.pop(player_id, None)
        if row is None:
            return
        self._stop_slide(player_id)
        self._order.remove(player_id)
        row.hide()
        row.setParent(None)
        row.deleteLater()
        self._fit()

    def clear(self) -> None:
        for player_id in list(self._rows):
            self.remove_row(player_id)

    def set_order(self, player_ids: list[int]) -> None:
        """Say where the cards are heading. Nothing moves until :meth:`arrange`."""
        if set(player_ids) != set(self._rows):
            raise ValueError("The order has to name every card on the board, once")
        self._order = list(player_ids)

    def arrange(self, animate: bool) -> None:
        """Send every card to its slot, sliding the ones that have to travel."""
        for index, player_id in enumerate(self._order):
            row = self._rows[player_id]
            target = self.slot(index)
            self._stop_slide(player_id)
            if row.pos() == target:
                continue
            if animate and row.isVisible():
                self._slide(row, target)
            else:
                row.move(target)

    # ------------------------------------------------------------------ internals

    def _size(self) -> QSize:
        return QSize(max(self.width(), 0), ROW_HEIGHT)

    def _fit(self) -> None:
        count = len(self._rows)
        self.setFixedHeight(max(count * (ROW_HEIGHT + GAP) - GAP, 0))

    def _slide(self, row: RankingRow, target: QPoint) -> None:
        animation = QPropertyAnimation(row, b"pos", row)
        animation.setDuration(SLIDE_MS)
        animation.setStartValue(row.pos())
        animation.setEndValue(target)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.finished.connect(lambda pid=row.player_id: self._stop_slide(pid))
        self._slides[row.player_id] = animation
        row.raise_()  # a card on its way passes over the ones it overtakes
        animation.start()

    def _stop_slide(self, player_id: int) -> None:
        """Forget a slide, finished or not. A card stopped half way stays where it is."""
        animation = self._slides.pop(player_id, None)
        if animation is not None:
            animation.stop()
            animation.deleteLater()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        for row in self._rows.values():
            row.resize(self.width(), ROW_HEIGHT)
