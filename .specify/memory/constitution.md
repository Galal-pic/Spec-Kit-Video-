<!--
  Sync Impact Report
  ===================
  Version change: 1.0.0 → 1.0.1
  Modified principles:
    - I. Code Quality: Relaxed function length limit (50 → 80 SHOULD / 120 MUST)
    - II. Testing Standards: Added 75% coverage baseline
    - III. UX Consistency: Scoped dual-mode parity to core patterns;
      softened /health endpoint requirement to structured status
    - IV. Performance Requirements: Replaced unenforceable 512 MB memory cap
      with bounded-search via existing config knobs
  Added sections: N/A
  Removed sections: N/A
  Templates requiring updates:
    - .specify/templates/plan-template.md         ✅ compatible
    - .specify/templates/spec-template.md          ✅ compatible
    - .specify/templates/tasks-template.md         ✅ compatible
    - .specify/templates/checklist-template.md     ✅ compatible
    - .specify/templates/agent-file-template.md    ✅ compatible
  Follow-up TODOs: None
-->
# Basket Reco Constitution

## Core Principles

### I. Code Quality

All production code MUST satisfy the following non-negotiable standards:

- **Type safety**: Every module MUST use type hints (`from __future__ import annotations`). `mypy` MUST pass with zero errors before merge.
- **Linting**: `ruff check` MUST pass with zero warnings. Line length limit is 100 characters.
- **Naming**: Node functions MUST be suffixed `_node`; internal helpers MUST be prefixed with `_`. Pydantic models MUST reside in `schemas.py` or a dedicated `models/` package.
- **Single responsibility**: Each graph node, solver component, and API endpoint MUST have one clearly defined purpose. Functions exceeding 80 lines SHOULD be decomposed; functions exceeding 120 lines MUST be decomposed or justified in a code comment explaining why splitting would harm readability.
- **No dead code**: Unused imports, variables, and unreachable branches MUST be removed. Backwards-compatibility shims are prohibited unless a deprecation period is documented.
- **Dependency discipline**: New third-party dependencies MUST be justified in the PR description. The solver (OR-Tools) and database (SQLite) layers MUST NOT import LLM-related packages.

**Rationale**: The solver is the source of truth in this system. Strict code quality ensures that constraint logic remains correct, auditable, and free of subtle bugs that could violate dietary safety guarantees.

### II. Testing Standards

All changes MUST maintain or improve test coverage (minimum baseline: 75% line coverage) according to these rules:

- **Offline-first testing**: The default test suite (`pytest -q`) MUST run without any API keys or network access. Tests requiring `OPENAI_API_KEY` MUST be marked with `@pytest.mark.integration`.
- **Solver correctness**: Every new constraint or objective term MUST have at least one dedicated test in `tests/test_solver_constraints.py` that verifies both feasible and infeasible scenarios.
- **Safety-critical paths**: Allergen filtering logic MUST have explicit tests for the dual-check pattern (attribute flag AND allergen list). Unknown allergen info MUST default to exclusion, and a test MUST verify this behavior.
- **Determinism**: Tests MUST be deterministic. Seeded data generation and solver determinism mean identical inputs MUST produce identical outputs. Flaky tests MUST be fixed or removed, never skipped.
- **Regression discipline**: Every bug fix MUST include a regression test that fails without the fix and passes with it.
- **Test organization**: Test classes MUST group related scenarios (e.g., `TestSolverFeasible`, `TestSolverInfeasible`). Shared fixtures MUST live in `conftest.py`.

**Rationale**: The system makes dietary safety decisions. Insufficient testing of constraint logic could result in allergen-unsafe recommendations. Offline-first testing ensures the full solver pipeline is verifiable without external dependencies.

### III. User Experience Consistency

All user-facing behavior MUST follow these standards:

- **Dual-mode parity**: Core request patterns (group size, dietary constraints, budget, restaurant preferences) MUST be supported in both LLM and offline modes. The offline heuristic parser and `_fallback_explanation()` MUST handle these core patterns. Advanced natural-language constructs that only the LLM can parse SHOULD degrade gracefully in offline mode with a clear user-facing message indicating the limitation.
- **Infeasibility transparency**: When the solver cannot find a solution, the system MUST return structured diagnostics via `_diagnose_infeasibility()` with specific reason codes (e.g., `NOT_ENOUGH_VEGETARIAN_MAINS`, `BUDGET_TOO_LOW`) and up to 3 actionable relaxation suggestions.
- **Response structure**: All successful responses MUST include a constraint-satisfaction checklist so users can verify their requirements were met.
- **Error messages**: User-facing errors MUST be descriptive and actionable. Internal exceptions MUST NOT leak to the API response. The `/health` endpoint MUST return a structured status response indicating service readiness and dependency health (e.g., database connectivity).
- **API contract stability**: The `/chat` endpoint request/response schema MUST NOT introduce breaking changes without a version bump in the API path or a documented migration guide.

**Rationale**: Users depend on this system for group meal coordination with real dietary constraints. Inconsistent behavior between modes or opaque failures erode trust and could cause safety issues.

### IV. Performance Requirements

All runtime behavior MUST meet these performance baselines:

- **Solver timeout**: The CP-SAT solver MUST enforce a 10-second hard timeout. If no solution is found within this window, the system MUST return an infeasibility diagnostic rather than hanging.
- **API response latency**: The `/chat` endpoint MUST respond within 15 seconds end-to-end in LLM mode, and within 5 seconds in offline mode, for requests with up to 10 group members.
- **Database efficiency**: Candidate retrieval MUST be bounded by `MAX_CANDIDATES` (default 200) and `TOP_K_RESTAURANTS` (default 10). Full table scans on the dishes table are prohibited for production queries.
- **Startup**: The server MUST be ready to accept requests within 10 seconds of launch, including auto-generation of `menu.db` if missing (for default seed/size).
- **Resource bounds**: The solver MUST use bounded search via configurable timeout and candidate limits (`MAX_CANDIDATES`, `TOP_K_RESTAURANTS`) to prevent unbounded resource consumption. LLM client initialization MUST be lazy (`_get_client()`) to avoid API calls at import time.

**Rationale**: Group meal ordering is time-sensitive. Users will not wait more than 15 seconds for a recommendation. The solver timeout prevents runaway computation on pathological inputs.

## Technical Constraints

The following constraints apply to all development on this project:

- **Python version**: 3.11+ is required. Features from newer versions MUST NOT be used until the minimum version is bumped in `pyproject.toml`.
- **Data layer**: SQLite via `MenuStore` context manager (`with MenuStore(db_path) as store:`). No ORM. Raw SQL in `models.sql`, query methods in `menu_store.py`.
- **Schema validation**: All data structures MUST use Pydantic v2 models. Enums (`DietType`, `AllergenType`, `DishCategory`) MUST be used for categorical fields; raw strings are prohibited for these domains.
- **LLM isolation**: The OpenAI client MUST be lazily initialized. Parse and Explain nodes MUST NOT be called when `OPENAI_API_KEY` is unset; the offline path MUST be used instead.
- **Configuration**: All configurable values MUST be exposed via environment variables (see `.env.example`). Hard-coded credentials are prohibited. Defaults MUST be documented in `config.py`.

## Development Workflow & Quality Gates

All contributions MUST pass through these quality gates:

1. **Pre-commit checks**: `ruff check basket_reco/` and `mypy basket_reco/` MUST pass with zero errors.
2. **Test gate**: `pytest -q` MUST pass. No test regressions allowed.
3. **Integration verification**: Changes to LLM nodes or prompts MUST be verified with `pytest tests/test_integration_openai_optional.py -v` when an API key is available.
4. **Code review**: All PRs MUST document which constitution principles were verified. The PR description MUST include a "Constitution Compliance" section listing relevant principles and pass/fail status.
5. **Commit discipline**: Each commit MUST represent a single logical change. Commit messages MUST follow the format: `type: description` (types: `feat`, `fix`, `refactor`, `test`, `docs`, `perf`).

## Governance

This constitution is the authoritative reference for all development practices on this project. It supersedes informal conventions, ad-hoc decisions, and undocumented patterns.

- **Amendment procedure**: Any change to this constitution MUST be proposed as a PR with a clear rationale. The PR MUST include a Sync Impact Report listing affected templates and downstream artifacts. All amendments MUST be approved before merge.
- **Versioning policy**: This constitution follows semantic versioning. MAJOR: principle removal or incompatible redefinition. MINOR: new principle or material expansion. PATCH: wording clarification or typo fix.
- **Compliance review**: At the start of each feature planning cycle (`/speckit.plan`), the Constitution Check section in the plan MUST verify alignment with all active principles. Violations MUST be documented in the Complexity Tracking table with justification.
- **CLAUDE.md synchronization**: When this constitution is amended, `CLAUDE.md` MUST be reviewed and updated to reflect any changes to commands, conventions, or architectural rules.

**Version**: 1.0.1 | **Ratified**: 2026-02-15 | **Last Amended**: 2026-02-15
