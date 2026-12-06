# typerApp

A football score prediction game for a group of friends, played at one keyboard. Players
predict the results of upcoming league matches; the app fetches the real ones from the
[football-data.org](https://www.football-data.org/) API (or takes them typed in by hand),
awards points and keeps a leaderboard.

![The matchday in the desktop version](docs/screenshots/gui-kolejka.png)

The project is built in stages for a Human–Computer Interaction university course:

| Stage | Description | Location | Tag |
|-------|-------------|----------|-----|
| 1 | Terminal UI (Textual) | `src/typerapp_tui` | `v1.0-tekstowy` |
| 2 | Desktop GUI (PySide6) | `src/typerapp_gui` | `v2.0-graficzny` |
| 3 | Specification and Figma prototype | `docs/` | – |

Both interfaces are the same game. The domain model, scoring, ranking, storage and the
controller live in `src/typerapp_core` and do not depend on any UI library, and the Polish
wording the two share lives in `src/typerapp_text`. The desktop version only replaces the
presentation layer: `git diff v1.0-tekstowy..v2.0-graficzny -- src/typerapp_core` is empty, and
a test guards the boundary between the packages.

```
typerapp_core   model, rules, ranking, storage, TyperController (the only door for a view)
typerapp_text   Polish sentences and the settings both interfaces offer
typerapp_tui    Textual screens and widgets
typerapp_gui    Qt window, pages and widgets
```

A view never touches the database or the rules. It calls the controller, and the controller
answers with events (an observer on a small event bus), so a card on screen changes when the
core says its match changed and not when the view happens to guess it did. Events published
from a worker thread reach the window as queued Qt signals, which is what makes fetching
results in the background safe.

## Predicting

There is no edit mode: the arrows pick the match and the field, digits fill the score, and a
match takes two keystrokes because the first digit jumps to the away field. Predictions save
themselves. `J` places the joker, which doubles everything that match pays out, and it can be
moved around until the matchday closes — five minutes before its first kickoff by default.

## Scoring

| | Points |
|---|---|
| Exact score | 5 |
| Right goal difference | 3 |
| Right winner or a draw | 2 |
| Both teams scored, guessed correctly | +1 |
| Right number of goals in the match | +1 |
| Every result of the matchday guessed | +5 |
| Joker | the match total ×2 |

Every number is editable in the settings, and setting one to zero switches that reward off.
The leaderboard is always recomputed, so changing the rules immediately reshuffles it.

## Running

```bash
uv sync
uv run python -m typerapp_gui      # the desktop window
uv run python -m typerapp_tui      # the terminal version
```

Copy `.env.example` to `.env` and paste a football-data.org key into it. The free plan covers
the five big leagues (Premier League, Serie A, La Liga, Bundesliga, Ligue 1) and the
Champions League, which are the competitions the app offers. It allows about ten requests a
minute, so the app asks for the whole season of a league in a single request and caches it
in SQLite: every matchday from the first one is there to browse.

- `S` (or `F5` in the window) fetches the season of the active league; the app also does it on
  start-up, quietly, when the cache is older than five minutes.
- `W` types a result in by hand, which is how the app works with no key and no network.
- `L` picks the league, `D` clears the data of the one that is active.

### Demo mode

```bash
uv run python -m typerapp_gui --demo
```

The same mode is the "Tryb demo" button. It builds a fresh game in memory every time it is
switched on: five players, last matchday played and predicted by all of them, the next one
open. Press `R` on the matchday page to play it out match by match and watch the points land
and the leaderboard move. Nothing is written to disk, so switching it off brings back the
real data untouched, and the demo can never go stale. (The terminal version takes the same
`--demo` flag.)

![A demo matchday after it was played out](docs/screenshots/gui-kolejka-rozegrana.png)

## The desktop version

One window: a header with the league and the player holding the keyboard (hot-seat), a sidebar
with four pages, and the page itself. Everything can be done with the keyboard or the mouse,
and `F1` shows every key for the page on screen.

| Page | What it does |
|------|--------------|
| Kolejka | the cards of a matchday, typing, joker, countdown to the deadline, matchdays one arrow apart |
| Ranking | the overall table and the table of every matchday; the cards slide to their new places |
| Profil | a player's figures and a line per matchday; opening one shows that player's predictions |
| Ustawienia | the rules, the source of the results, the players and the league |

![The ranking, mid-slide](docs/screenshots/gui-ranking.png)

How it follows from the terminal version's logic, without repeating it:

- **Only what changed is redrawn.** A result arriving updates one card, the points count up
  from zero on it, and the ranking keeps one card per player and slides each to its new place.
  The ▲▼ beside a name mean "since you last looked", also for results that came in while the
  page was out of sight.
- **Fetching never freezes the window.** The request runs on a worker thread of its own, the
  header button pulses while it waits, and a failure comes back as a Polish sentence. The
  window waits for a running fetch before it closes, and refuses to switch the demo under it.
- **Typing a result by hand** is `W` on a card, the "Wpisz wynik" button, or the right button
  on the card; the dialog takes two numbers the way a prediction does.
- **Messages slide into the corner** and go away by themselves, instead of a line of text at
  the bottom that nobody reads.

![Typing a result by hand](docs/screenshots/gui-wynik.png)

![Profile](docs/screenshots/gui-profil.png)

![Settings](docs/screenshots/gui-ustawienia.png)

The look is defined once in `src/typerapp_gui/theme.py`: the same dark theme with the green of
the pitch as the terminal version, as named colours from which the whole stylesheet is built.
A test checks that the two versions use the same palette.

## The terminal version

![Main menu](docs/screenshots/menu.svg)

![Matchday](docs/screenshots/kolejka.svg)

![Ranking](docs/screenshots/ranking.svg)

![Settings](docs/screenshots/ustawienia.svg)

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format .
```

The tests cover the core (scoring, ranking, storage, synchronisation) and drive both
interfaces the way a player does: the terminal one through Textual's `Pilot`, the window
through `pytest-qt`, pressing real keys and clicking real buttons against an in-memory
database, off screen. The API client is tested against a recorded answer, so nothing touches
the network.
