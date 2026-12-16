# Poly — Polymarket Sports Odds Finder

**A local screener for high-probability sports markets on Polymarket, with one-click LLM prompt export for value analysis.**

<!-- Screenshot: save as docs/screenshot.png, then uncomment the next line -->
<!-- ![Poly dashboard](docs/screenshot.png) -->

Poly scans Polymarket sports markets priced in a configurable implied-probability band (default **0.65–0.82**), filtered to sports and leagues major sportsbooks cover (Pinnacle, Circa, DraftKings, FanDuel), and formats the board for instant value analysis — including a customizable prompt block ready to paste into ChatGPT, Claude, Grok, or Gemini.

## Setup

Requires Python 3:

```bash
pip3 install -r requirements.txt
```

## Running it

```bash
python3 app.py
```

Open http://127.0.0.1:5055 in your browser, click **Fetch Games**, and tune probability bands, liquidity, and time horizon in the Settings drawer — no code edits needed. Settings persist in `localStorage`.

## Features

- **Presets** — Safe Board (0.65–0.82), Wide Value Hunt (0.60–0.85), MLB 1+ Bases, Esports Focus
- **Six-sport focus** — Esports (CS2, League of Legends), Tennis, MLB, Soccer, NFL/NCAAF, with deep prop sets
- **Fast** — multi-threaded fetching with connection pooling and in-memory TTL caching; filter toggles respond in <50ms
- **LLM copy** — checkbox-select rows (or Top 14 by algorithm) and copy a prompt block; templates for +EV edge analysis, lineups/injuries/weather, clean Markdown, or your own
- **Display** — probability %, American, or decimal odds; instant search by team/player/matchup; direct Polymarket links on every row

## API

- `GET /api/games` — filtered games and LLM subset. Query params: `sport`, `live=1`, `dense=1`, `deep=1`, `min_prob`, `max_prob`, `target_prob`, `min_liq`, `window_hours`, `force=1`
- `GET /api/sports` — configured sports, labels, and default windows

Personal project, in active use.
