# Poly — AI Context

## Product definition
Poly is a local Python/Flask application that discovers Polymarket sports markets, filters and ranks them using market-structure criteria, and exports a compact slate/prompt for independent LLM analysis.

## Critical analytical boundary
**Poly is a screener, not a bettor.** Its ranking score is a selection heuristic. It does not estimate fair probability, expected value, or whether a selection is good. Independent analysis must establish probabilities and validate current conditions. Preserve this distinction in code, UI, docs, and generated prompts.

## Current pipeline
The documented V3.2 flow in `app.py` is:
1. **Discover** markets from the Polymarket Gamma API.
2. **Normalize and classify** markets into winner, line, total, or prop; reject unrecognized types.
3. **Admit** markets using class-aware price, liquidity, spread, and time gates.
4. **Score** admitted markets using price fit, depth, friction, activity, and class prior.
5. **Select** a slate with per-game, per-class, and per-sport caps.
6. **Present/export** filtered markets and LLM-ready context through the Flask API and UI.

The score components and weights are preference encodings for screening, not measured win probabilities.

## Data semantics and invariants
- Inspect `app.py` constants and functions before changing market admission or ranking.
- Binary market `bestBid`/`bestAsk` fields describe outcome 0; outcome 1 prices require the complementary conversion documented in the source.
- Markets with missing or one-sided books need explicit handling; do not treat absent prices as valid quotes.
- Event `live` flags and scheduled start times can disagree; source documents a start-time guard for live classification.
- Market and event identifiers, parent-child event relationships, and per-game caps affect deduplication and selection.
- The time model uses a local-day cutoff and configurable timezone (`APP_TZ`); do not silently substitute UTC or browser-local time.
- League filtering is documented as a final admission gate, and `price_basis` changes gate inputs while score price remains ask-based. Verify current implementation before changing.

## Repository navigation
- `app.py` — backend, source integration, normalization, classification, gates, scoring, selection, and API routes.
- `templates/` — Flask-rendered UI templates (confirm actual filenames).
- `static/` or other frontend directories — inspect actual repository layout before assuming.
- `requirements.txt` — Python runtime dependencies.
- `README.md` — setup, operation, features, and API overview.

## External dependencies and operational behavior
- Main documented source: Polymarket Gamma API.
- HTTP requests use a shared requests session with retry and connection-pool configuration in `app.py`.
- Caching, worker count, fetch horizon, and TTL are operational behavior; inspect their call sites before changing.
- Never assume a third-party source is available, complete, or current without checking the returned data.

## Validation
- Install dependencies with `pip3 install -r requirements.txt` in an isolated environment.
- Discover the repository's actual tests before selecting a test command. Do not invent a pytest suite or claim tests passed without running them.
- At minimum, use Python syntax compilation for changed Python modules when relevant.
- Exercise API response shape and boundary cases for changes to filtering, scoring, time handling, or market classification.

## LLM export contract
Exported prompts should distinguish source facts from analyst judgment, include the market timestamp/context where available, and explicitly require independent verification of current odds, lineups, injuries, and other external factors. Never fabricate missing fields or silently promote a screening score into a probability.
