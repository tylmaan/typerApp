"""The cheat sheet under F1: every key, for the page the player is on and for the whole window."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from typerapp_gui.dialogs import Dialog
from typerapp_gui.theme import SPACING

#: ``(keys, what they do)`` for the whole window.
GENERAL: tuple[tuple[str, str], ...] = (
    ("Ctrl+1 … 4", "strona: Kolejka, Ranking, Profil, Ustawienia"),
    ("Ctrl+← / Ctrl+→", "poprzedni / następny gracz przy klawiaturze"),
    ("Ctrl+D", "tryb demo włącz / wyłącz"),
    ("F5", "pobierz wyniki z internetu"),
    ("F1", "ta ściąga"),
    ("Ctrl+Q", "wyjście"),
)

#: ``(keys, what they do)`` for every page, by the key the window knows it under.
PAGES: dict[str, tuple[str, tuple[tuple[str, str], ...]]] = {
    "matchday": (
        "Kolejka",
        (
            ("↑ ↓", "poprzedni / następny mecz"),
            ("← →", "pole wyniku gospodarzy / gości"),
            ("0–9", "wpisz wynik; dwie cyfry to jeden mecz"),
            ("+ / − lub kółko", "zmień wynik o jeden"),
            ("J", "joker na tym meczu (mnoży punkty)"),
            ("[ ]  lub  Shift+← →", "poprzednia / następna kolejka"),
            ("W", "wpisz prawdziwy wynik meczu"),
            ("S", "pobierz wyniki"),
            ("R", "tryb demo: rozegraj kolejkę"),
            ("prawy przycisk", "menu karty meczu"),
        ),
    ),
    "ranking": (
        "Ranking",
        (
            ("↑ ↓", "gracz"),
            ("← →  lub  [ ]", "ranking ogólny i kolejek"),
            ("Enter lub dwuklik", "profil gracza"),
        ),
    ),
    "profile": (
        "Profil",
        (
            ("↑ ↓", "kolejka"),
            ("Enter lub dwuklik", "typy z tej kolejki"),
        ),
    ),
    "settings": (
        "Ustawienia",
        (
            ("↑ ↓", "opcja"),
            ("0–9, Backspace", "wpisz liczbę"),
            ("+ − lub ← →", "zmień o jeden"),
            ("A / U", "dodaj / usuń gracza"),
            ("L / D", "zmień ligę / usuń jej dane"),
            ("R", "przywróć domyślne zasady"),
        ),
    ),
}


class HelpDialog(Dialog):
    def __init__(self, page: str, parent: QWidget | None = None) -> None:
        title, entries = PAGES.get(page, ("", ()))
        super().__init__("Skróty klawiszowe", parent)
        self.setMinimumWidth(560)
        self.page = page
        if entries:
            self._section(title, entries)
        self._section("Cała aplikacja", GENERAL)
        close = self.button("Zamknij", "primary")
        close.clicked.connect(self.accept)
        close.setDefault(True)
        self.buttons(close)
        self.hint("Esc lub F1 zamyka · wszystko da się też zrobić myszą")
        close.setFocus()

    def _section(self, title: str, entries: tuple[tuple[str, str], ...]) -> None:
        heading = QLabel(title.upper(), self)
        heading.setProperty("role", "section")
        self.column.addWidget(heading)
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING * 2)
        grid.setVerticalSpacing(4)
        for row, (keys, what) in enumerate(entries):
            key_label = QLabel(keys, self)
            key_label.setObjectName("keys")
            grid.addWidget(key_label, row, 0, Qt.AlignmentFlag.AlignLeft)
            grid.addWidget(QLabel(what, self), row, 1)
        grid.setColumnStretch(1, 1)
        self.column.addLayout(grid)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_F1:  # the key that opened it closes it
            self.accept()
            event.accept()
            return
        super().keyPressEvent(event)

    @property
    def keys(self) -> list[str]:
        return [label.text() for label in self.findChildren(QLabel) if label.objectName() == "keys"]
