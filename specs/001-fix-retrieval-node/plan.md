# Implementation Plan: Fix Retrieval Node

**Branch**: `001-fix-retrieval-node` | **Date**: 2026-02-15 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `/specs/001-fix-retrieval-node/spec.md`

## Summary

The LangGraph retrieval node has quality, latency, and reliability issues
stemming from weak restaurant ranking, ignored configuration, missing
allergen pre-filtering, redundant database connections, and generic error
handling. This plan targets the retrieval layer (`menu_store.py` retrieval
methods and `build_graph.py` node wiring) with four workstreams: enhanced
ranking with dietary coverage boost, config integration for 5 unused settings,
DB query optimization with restaurant metadata caching, and structured error
diagnostics — backed by a new 10+ test suite.

## Technical Context

**Language/Version**: Python 3.11+
**Primary Dependencies**: LangGraph, Pydantic v2, OR-Tools (solver, unchanged), SQLite3 (stdlib)
**Storage**: SQLite via `MenuStore` context manager — raw SQL, no ORM
**Testing**: pytest (offline-first, no API keys needed for retrieval tests)
**Target Platform**: Linux/Windows server (FastAPI backend)
**Project Type**: Single project
**Performance Goals**: Retrieval < 2s offline mode for 500 restaurants / 5,000 dishes (SC-003)
**Constraints**: No schema changes, no new dependencies, method signatures preserved (FR-011)
**Scale/Scope**: Current: 25 restaurants / 450 dishes. Target validation: 500 / 5,000.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Gate | Status |
|-----------|------|--------|
| I. Code Quality — Type safety | All new/modified code uses type hints, `mypy` passes | PASS |
| I. Code Quality — Linting | `ruff check` passes, 100 char line limit | PASS |
| I. Code Quality — Naming | Node function: `retrieve_candidates_node` (suffix `_node`). Helpers: `_rank_restaurants`, `_get_open_restaurants_within_budget` (prefix `_`) | PASS |
| I. Code Quality — Single responsibility | Ranking logic in `_rank_restaurants()`, filtering in `get_candidate_dishes()`, node wiring in `retrieve_candidates_node()` — each has one purpose | PASS |
| I. Code Quality — No dead code | Remove the `pass` no-op allergen block (menu_store.py:100-104) | PASS |
| I. Code Quality — Dependency discipline | No new dependencies. `menu_store.py` imports only `config.settings` (no LLM packages) | PASS |
| II. Testing — Offline-first | All new tests run without API keys or network | PASS |
| II. Testing — Safety-critical paths | Allergen pre-filtering tests verify dual-check pattern | PASS |
| II. Testing — Determinism | Tests use seeded fixtures from `conftest.py` | PASS |
| II. Testing — Coverage | 10+ new test cases (FR-013), maintaining ≥75% line coverage | PASS |
| III. UX Consistency — Dual-mode parity | `run_graph_offline()` uses same retrieval code as graph pipeline | PASS |
| III. UX Consistency — Infeasibility transparency | Diagnostic reason codes (FR-009) feed into explain node | PASS |
| IV. Performance — Database efficiency | SQL-level filtering replaces full table scan (FR-008). `MAX_CANDIDATES` enforced (FR-002) | PASS |
| IV. Performance — Resource bounds | Candidate count bounded by `MAX_CANDIDATES`. Restaurant count bounded by `TOP_K_RESTAURANTS` | PASS |

No violations. Complexity Tracking table not needed.

## Project Structure

### Documentation (this feature)

```text
specs/001-fix-retrieval-node/
├── plan.md                              # This file
├── spec.md                              # Feature specification
├── research.md                          # Phase 0: research findings
├── data-model.md                        # Phase 1: data model reference
├── quickstart.md                        # Phase 1: development quickstart
├── contracts/
│   └── retrieval-node-contract.md       # Phase 1: internal API contract
├── checklists/
│   └── requirements.md                  # Spec quality checklist
└── tasks.md                             # Phase 2: task list (via /speckit.tasks)
```

### Source Code (repository root)

```text
basket_reco/
├── config.py                  # Settings (unchanged — already defines the 5 vars)
├── schemas.py                 # Pydantic models (unchanged)
├── db/
│   ├── models.sql             # DB schema (unchanged)
│   └── menu_store.py          # MODIFIED: ranking, filtering, SQL optimization
├── graph/
│   ├── state.py               # State definition (unchanged — restaurant_meta field exists)
│   └── build_graph.py         # MODIFIED: node wiring, caching, error classification
└── utils/
    └── validation.py          # is_dish_safe_for_person() (unchanged — reused by retrieval)

tests/
├── conftest.py                # MODIFIED: new fixtures for retrieval testing
├── test_retrieval.py          # NEW: retrieval-specific test suite (10+ tests)
├── test_solver_constraints.py # Unchanged
├── test_graph_offline_mock.py # Unchanged (existing 2 retrieval tests remain)
└── test_e2e_offline.py        # Unchanged
```

**Structure Decision**: Single project layout. Only 2 source files modified
(`menu_store.py`, `build_graph.py`), 1 new test file created (`test_retrieval.py`),
and 1 fixture file extended (`conftest.py`).

## Complexity Tracking

> No Constitution Check violations. This table is intentionally empty.

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| *(none)* | — | — |
