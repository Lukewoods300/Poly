# Agent Instructions

## Mission
Maintain Poly as a local Polymarket sports-market screener and analysis-input generator. It screens and ranks markets; it does not determine fair value, estimate an edge, or make betting decisions.

## Required reading
1. Read `README.md` for setup, UI, and API behavior.
2. Read `docs/AI_CONTEXT.md` for the screening pipeline, data semantics, and analytical boundaries.
3. Read the relevant implementation, templates, and tests before editing. Treat the live implementation as authoritative if documentation is stale, and call out discrepancies.

## Non-negotiable constraints
- Preserve the distinction between screening/ranking and independent probability or value analysis. A score is not a probability, recommendation, or expected-value estimate.
- Never invent market prices, liquidity, spread, timestamps, injuries, lineups, sportsbook odds, or source coverage.
- Preserve the semantics of outcome-specific bid/ask conversion, market classification, admission gates, rejection diagnostics, and timezone handling.
- Do not weaken liquidity/spread/time gates or alter score weights, class priors, price bands, or slate selection policy without explicit task authorization.
- Keep external API behavior, retries, caching, and concurrency bounded and observable.
- Do not add credentials or secrets to source, logs, fixtures, prompts, or documentation.
- Keep changes scoped. Do not mix UI restyling with changes to market admission or scoring.

## Working procedure
1. Trace the data path: source discovery -> normalization/classification -> admission -> scoring -> slate selection -> API/UI/LLM export.
2. Identify the relevant market classes and edge cases before editing.
3. Check existing tests and fixtures; add or update tests for semantic changes.
4. Run the available test suite and relevant targeted checks. If no test command is configured, state that and run syntax/static checks that are actually available.
5. Report exact files changed, commands run, results, and any market-data assumptions.

## Analytical safety
The app is a screening tool, not a source of betting advice. Keep UI labels and exported prompts explicit about what is measured, what is filtered, and what still requires independent verification. Never present the internal score as probability or EV.
