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

## Implementation map (verified repository paths)

Status labels: **VERIFIED** means the path exists in the inspected branch. Detailed function-level ownership and scoring semantics remain **SOURCE-TO-VERIFY** unless explicitly stated below.

| Area | Entry points / files | Agent guidance |
|---|---|---|
| Backend and API | `app.py` | Primary backend module. Trace discovery, normalization, classification, gates, scoring, slate selection, caching, concurrency, and route handlers from actual definitions/call sites. |
| Browser UI | `templates/index.html` | Inspect UI controls, API requests, rendering, prompt export, and client-side defaults together with backend response shapes. |
| Runtime dependencies | `requirements.txt` | Treat this as the dependency declaration; do not add packages casually. |
| Agent instructions/context | `AGENTS.md`, `docs/AI_CONTEXT.md` | Keep analytical boundaries and verified implementation claims aligned. |

### Data and decision path

Documented conceptual pipeline: Polymarket Gamma API discovery → normalization/classification → admission gates → screening score → slate selection → Flask API/UI → optional LLM prompt export.

This is a **screening pipeline**, not a probability model. Keep these concepts separate:
- **Source facts:** fields actually returned by Polymarket or another identified source, with timestamps and missingness preserved.
- **Derived market metrics:** normalized outcome prices, spread, liquidity, time-to-start, and internal ranking features.
- **Screening outputs:** admission/rejection and ranking/selection decisions.
- **External analyst judgments:** fair probability, sportsbook consensus, injuries, lineups, weather, edge, and expected value. Poly must not fabricate or silently claim to have verified these.

### Change-impact map

| Change | Inspect together |
|---|---|
| Market discovery, API resilience, caching | `app.py`, dependency declarations, response handling and cache call sites |
| Classification or market types | `app.py`, representative Gamma fixtures/responses if present, UI labels |
| Price conversion, gates, score weights | `app.py`, all callers, tests/fixtures if present, exported prompt semantics |
| Slate selection/deduplication | `app.py`, per-game/class/sport caps, UI selection behavior |
| API or LLM export shape | `app.py`, `templates/index.html`, README API section and prompt templates |

### Contract gaps to resolve from source

The repository currently documents the pipeline at a conceptual level. Before modifying or documenting exact formulas, build a source-backed reference for:
1. Market classes and their recognition predicates.
2. Outcome-specific bid/ask conversion, including missing and one-sided books.
3. Admission gates by class, configured thresholds, and rejection reasons.
4. Each score component, normalization, weight, and class prior.
5. Slate caps, deduplication keys, and tie-breaking.
6. API response schemas and LLM export fields.
7. Cache keys/TTLs, worker limits, retry behavior, and stale/error behavior.
8. Timezone and live/start-time precedence.

Do not infer formulas from labels or old documentation. Link each definition to the current source location and mark unimplemented or unverified behavior explicitly.
