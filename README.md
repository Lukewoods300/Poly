# Polymarket Sports Odds Finder V2

A high-performance local web app and screener for finding high-probability sports markets on Polymarket currently priced between **0.65 and 0.82 implied probability** (customizable live in the UI).

Filtered strictly to sports and leagues that major sportsbooks cover (Pinnacle, Circa, DraftKings, FanDuel), formatted for instant value analysis, and equipped with a customizable **LLM Prompt Block** ready to paste straight into ChatGPT, Claude, Grok, or Gemini.

---

## What's New in V2

- **No-Code Settings & Tunables Drawer**: Adjust Min/Max Probability, Target Prob, Minimum Liquidity, and Time Window directly in the browser. Click **"Save as My Defaults"** and your settings persist in `localStorage` across restarts.
- **One-Click Presets**: Quick switch between *Safe Board (0.65–0.82)*, *Wide Value Hunt (0.60–0.85)*, *MLB 1+ Bases*, and *Esports Focus*.
- **Blazing Fast Concurrent Caching**: Multi-threaded parallel fetching (`ThreadPoolExecutor` + `requests.Session` pooling) and in-memory TTL caching. Secondary requests and filter toggles respond in **<50ms**.
- **Specialized 6-Sport Focus**: High-fidelity series/tag IDs and deep prop sets for:
  - **Esports (CS2 & League of Legends)**
  - **Tennis (ATP, WTA, Grand Slams)**
  - **MLB (Baseball)**
  - **Soccer (EPL, Champions League, Europa League, La Liga, Serie A, Bundesliga, MLS)**
  - **NFL & NCAAF (CFB)** (extended weekend slate windows)
- **Interactive Checkbox Selection for LLM Copy**: Check or uncheck individual rows to cherry-pick which bets get copied into your prompt block. Quick buttons: *Select Top 14 (Algo)*, *Select All*, *Deselect All*.
- **Customizable LLM Prompt Templates**:
  - `+EV Sportsbook Edge Analysis` (cross-reference against sharp bookmakers, strip vig, calculate expected value)
  - `Lineups, Injuries & Weather` (check confirmed lineups, starting pitchers/QBs, weather conditions)
  - `Clean Markdown Table Only` (classic raw table)
  - `Custom Saved Template` (your own prompt instructions with `{table}` dynamically inserted)
- **Direct Polymarket Links**: Clickable ↗ link on every row to jump straight to the event page on Polymarket.
- **Multi-Format Odds Display**: Switch between **Prob %** (`74.5%`), **American** (`-292`), and **Decimal** (`1.34x`).
- **Instant Search Bar**: Filter visible rows in real time by team, player, or matchup without refetching.

---

## Setup (One-time)

You need Python 3:

```bash
pip3 install -r requirements.txt
```

---

## Running It

```bash
python3 app.py
```

Open **http://127.0.0.1:5055** in your browser.

- Click **Fetch Games** to load current markets.
- Click **⚙️ Settings & Tunables** to tweak probability bands, liquidity, or horizon without touching Python code.
- Toggle between **All Sports** or pick a focused sport like **CS2**, **MLB**, **NFL**, etc.
- Click **📋 Copy Prompt** to copy the selected bets and instructions directly into your clipboard.

---

## API Endpoints

- `GET /api/games`: Returns filtered games and LLM subset.
  - Query params: `sport`, `live=1`, `dense=1`, `deep=1`, `min_prob`, `max_prob`, `target_prob`, `min_liq`, `window_hours`, `force=1`.
- `GET /api/sports`: Returns list of configured sports, labels, and default windows.
