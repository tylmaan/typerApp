"""Small windows that ask the player something and go away.

They are opened without blocking (``open()``), and the page that asked reads the answer when the
dialog is accepted. That keeps the event loop running, which the clock and the results coming in
from a worker thread depend on, and it lets a test drive a dialog like a player would.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from typerapp_core.models import Match, Score
from typerapp_gui.theme import SPACING
from typerapp_gui.transitions import fade_window
from typerapp_gui.widgets.score_field import ScoreField
from typerapp_text.settings import LeagueOption

MIN_WIDTH = 400


class Dialog(QDialog):
    """The frame all the dialogs share: a titled card, modal over the window that opened it."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("dialog")
        self.setModal(True)
        self.setMinimumWidth(MIN_WIDTH)
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(SPACING * 2, SPACING * 2, SPACING * 2, SPACING * 2)
        self.column.setSpacing(SPACING)

        self.heading = QLabel(title, self)
        self.heading.setProperty("role", "title")
        self.heading.setWordWrap(True)
        self.column.addWidget(self.heading)

    def buttons(self, *buttons: QPushButton) -> None:
        row = QHBoxLayout()
        row.setSpacing(SPACING)
        row.addStretch(1)
        for button in buttons:
            row.addWidget(button)
        self.column.addLayout(row)

    def button(self, text: str, role: str) -> QPushButton:
        button = QPushButton(text, self)
        button.setProperty("role", role)
        return button

    def hint(self, text: str) -> None:
        label = QLabel(text, self)
        label.setProperty("role", "muted")
        self.column.addWidget(label)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        fade_window(self)


class Confirm(Dialog):
    """Asked before anything that cannot be undone. The cursor starts on "No"."""

    def __init__(
        self, question: str, confirm: str = "Tak, usuń", parent: QWidget | None = None
    ) -> None:
        super().__init__(question, parent)
        self.yes = self.button(confirm, "danger")
        self.no = self.button("Nie", "primary")
        self.yes.clicked.connect(self.accept)
        self.no.clicked.connect(self.reject)
        self.buttons(self.yes, self.no)
        self.hint("Enter zatwierdź · Esc anuluj")
        self.no.setDefault(True)
        self.no.setFocus()


class NamePrompt(Dialog):
    """Asks for a single line of text, used for adding a player."""

    def __init__(self, title: str, placeholder: str = "", parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText(placeholder)
        self.column.addWidget(self.edit)
        self.add = self.button("Dodaj", "primary")
        cancel = self.button("Anuluj", "secondary")
        self.add.clicked.connect(self._submit)
        cancel.clicked.connect(self.reject)
        self.edit.returnPressed.connect(self._submit)
        self.buttons(self.add, cancel)
        self.hint("Enter zatwierdź · Esc anuluj")
        self.edit.setFocus()

    @property
    def value(self) -> str:
        return self.edit.text().strip()

    def _submit(self) -> None:
        """An empty name is a way of changing one's mind: nothing is added."""
        if self.value:
            self.accept()
        else:
            self.reject()


class ResultDialog(Dialog):
    """Typing in a real result by hand: the fallback when the source has nothing.

    The two numbers are typed like a prediction: a digit sets the field and moves on, and the
    result can be saved once both are in.
    """

    def __init__(self, match: Match, parent: QWidget | None = None) -> None:
        super().__init__("Wynik meczu", parent)
        self.match = match
        self.home = ScoreField(self)
        self.away = ScoreField(self)
        if match.score is not None:
            self.home.set_value(match.score.home)
            self.away.set_value(match.score.away)

        home_team = QLabel(match.home_team, self)
        home_team.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        away_team = QLabel(match.away_team, self)
        colon = QLabel(":", self)
        colon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row = QHBoxLayout()
        row.setSpacing(SPACING)
        row.addWidget(home_team, 1)
        row.addWidget(self.home)
        row.addWidget(colon)
        row.addWidget(self.away)
        row.addWidget(away_team, 1)
        self.column.addLayout(row)

        self.save = self.button("Zapisz", "primary")
        cancel = self.button("Anuluj", "secondary")
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        self.buttons(self.save, cancel)
        self.hint("0-9 wpisz · ←→ pole · Enter zapisz · Esc anuluj")

        self.home.changed.connect(lambda _value: self._refresh())
        self.away.changed.connect(lambda _value: self._refresh())
        self.home.entered.connect(self.away.setFocus)
        self.away.entered.connect(self.save.setFocus)
        self.home.navigate.connect(lambda dx, _dy: self.away.setFocus() if dx > 0 else None)
        self.away.navigate.connect(lambda dx, _dy: self.home.setFocus() if dx < 0 else None)
        self._refresh()
        self.home.setFocus()

    @property
    def score(self) -> Score | None:
        if self.home.value is None or self.away.value is None:
            return None
        return Score(self.home.value, self.away.value)

    def _refresh(self) -> None:
        self.save.setEnabled(self.score is not None)


class LeaguePicker(Dialog):
    """Picks one league and season from the ones on offer; the answer is its key."""

    def __init__(
        self,
        options: Sequence[LeagueOption],
        current: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Którą ligę typujemy?", parent)
        self._options = list(options)
        self.list = QListWidget(self)
        for option in self._options:
            mark = "▸ " if option.key == current else "  "
            item = QListWidgetItem(f"{mark}{option.league}   {option.season}")
            item.setData(Qt.ItemDataRole.UserRole, option.key)
            self.list.addItem(item)
        self.list.setCurrentRow(
            next((i for i, o in enumerate(self._options) if o.key == current), 0)
        )
        self.list.itemActivated.connect(lambda _item: self.accept())
        self.column.addWidget(self.list)
        choose = self.button("Wybierz", "primary")
        cancel = self.button("Anuluj", "secondary")
        choose.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        self.buttons(choose, cancel)
        self.hint("↑↓ wybór · Enter zmień · Esc anuluj")
        self.list.setFocus()

    @property
    def chosen(self) -> LeagueOption | None:
        row = self.list.currentRow()
        return self._options[row] if 0 <= row < len(self._options) else None
