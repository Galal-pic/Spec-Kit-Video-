# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install in dev mode
pip install -e ".[dev]"

# Run all offline tests (no API key needed)
pytest -q

# Run a single test file
pytest tests/test_solver_constraints.py -v

# Run a single test by name
pytest tests/test_solver_constraints.py -k "test_name" -v

# Integration tests (requires OPENAI_API_KEY)
pytest tests/test_integration_openai_optional.py -v

# Lint
ruff check basket_reco/

# Type check
mypy basket_reco/

# Generate synthetic menu data
python -m basket_reco.data.generate_synth_data --seed 42 --output ./menu.db

# Run FastAPI server (auto-generates menu.db if missing)
python -m basket_reco.app.server
```

## Architecture

A 4-node LangGraph pipeline that converts natural-language meal requests into optimized group food baskets:

1. **Parse node** (`build_graph.py`) — LLM (OpenAI Responses API with structured output) converts text → `GroupMealRequest`
2. **Retrieve node** — Ranks restaurants by soft preferences (cuisine, delivery time, price tier), pulls candidate `Dish` objects from SQLite
3. **Solve node** — OR-Tools CP-SAT solver assigns dishes to people, enforcing hard constraints (budget, diets, allergens, restaurant minimums) and maximizing an objective (popularity + cuisine match - delivery fees). 10-second timeout.
4. **Explain node** — LLM formats the solution into a markdown response with a constraint-satisfaction checklist

State flows through a `GraphState` TypedDict (`graph/state.py`). Each node returns a partial dict that LangGraph merges into state.

**Offline mode**: When `OPENAI_API_KEY` is unset, `server.py` uses `_run_offline()` with a regex heuristic parser and `_fallback_explanation()` — same retrieval/solver logic, no LLM calls.

## Key Design Rules

- **Solver is source of truth** — The LLM never invents dish data. All dish attributes come from the database. The solver guarantees constraint satisfaction.
- **Safety-first allergens** — Gluten allergy requires BOTH `gluten_free=True` AND `"gluten" not in allergens`. Unknown allergen info → dish excluded. Shared items (sides/drinks/desserts) must be safe for ALL group members; personal mains only need to be safe for that person.
- **Deterministic** — Seeded data generator and deterministic solver mean same inputs → same outputs.
- **Infeasibility diagnostics** — When the solver can't find a solution, `_diagnose_infeasibility()` returns reason codes (e.g., `NOT_ENOUGH_VEGETARIAN_MAINS`, `BUDGET_TOO_LOW`) and up to 3 suggested relaxations.

## Code Conventions

- **Line length**: 100 chars (ruff). **Target**: Python 3.11+
- **Type hints** used throughout with `from __future__ import annotations`
- **Pydantic v2** models for all data structures (`schemas.py`). Key enums: `DietType`, `AllergenType`, `DishCategory`
- **Database**: `MenuStore` is a context manager (`with MenuStore(db_path) as store:`)
- **OpenAI client**: lazily initialized in `_get_client()` to avoid API calls at import time
- **Node functions**: suffixed `_node`, helpers prefixed with `_underscore`
- **Testing**: pytest fixtures in `conftest.py`; test classes group related scenarios (`TestSolverFeasible`, etc.); integration tests use `@pytest.mark.integration`

## Environment Variables

Configured via `.env` (see `.env.example`). Key vars: `OPENAI_API_KEY`, `OPENAI_MODEL_PLANNER` (default `gpt-4o-mini`), `OPENAI_MODEL_EXPLAINER` (default `gpt-4o-mini`), `DB_PATH` (default `./menu.db`), `TOP_K_RESTAURANTS` (default 10), `MAX_CANDIDATES` (default 200).


## important note
after major changes , please update this file (@CLUADE.md) and keep this file up-to date with projects status 
