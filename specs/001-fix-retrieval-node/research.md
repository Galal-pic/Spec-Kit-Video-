# Research: Fix Retrieval Node

**Branch**: `001-fix-retrieval-node` | **Date**: 2026-02-15

## R1: Current Retrieval Architecture & Deficiencies

**Decision**: The retrieval node has 5 categories of issues that require targeted fixes
within the existing architecture (no new dependencies, no schema changes).

**Findings from code review**:

### Quality Issues (menu_store.py:128-152)

1. `_rank_restaurants()` loads ALL restaurants via `get_all_restaurants()` (full table scan),
   then filters `open_now` in Python.
2. Cuisine matching uses a hardcoded +50 bonus; `spicy_preference` and `style_tags`
   from `SoftPreferences` are never read.
3. Delivery fee penalty `score -= r.delivery_fee * 0.5` has no normalization.
4. Price tier penalty only applied when `total_budget < 300` — arbitrary threshold.
5. No dietary coverage scoring at all; all diet filtering deferred to solver.
6. `min_order` not checked against `total_budget`.

### Config Issues (config.py:26-30 vs build_graph.py:66,292)

- `TOP_K_RESTAURANTS`, `MAX_CANDIDATES`, `DIET_COVERAGE_WEIGHT`, `TAG_MATCH_BONUS`,
  `ALLERGEN_FILTER_ENABLED` — all defined in `Settings` class but never imported
  or read by retrieval code.
- Both `retrieve_candidates_node()` and `run_graph_offline()` hardcode
  `top_k_restaurants=10`.

### Latency Issues

- `get_all_restaurants()` fetches entire restaurants table per request.
- Solver node opens a second `MenuStore` connection (build_graph.py:101) to
  fetch `restaurant_meta` that retrieval already had access to.
- `get_candidate_dishes()` returns unbounded dish count (ignores `MAX_CANDIDATES`).

### Error Handling Issues (build_graph.py:67-73)

- Generic `except Exception` catches all errors with no classification.
- Empty candidate lists return silently without diagnostic reason.
- `_rank_restaurants()` returns `[]` with only a `log.warning`.

### Test Coverage (test_graph_offline_mock.py:76-94)

- Only 2 tests: `test_retrieve_with_db` (happy path) and
  `test_retrieve_no_request` (null request).
- No coverage for ranking logic, allergen filtering, config integration,
  diagnostics, or error classification.

**Rationale**: Targeted fixes in `menu_store.py` (ranking + filtering) and
`build_graph.py` (node + state wiring) address all issues without touching
solver, schema, or parse/explain nodes.

**Alternatives considered**:
- Adding a separate "re-ranking" LangGraph node: Rejected — adds complexity
  without benefit; ranking belongs in retrieval.
- Using a vector database for semantic dish matching: Rejected — overkill for
  structured menu data with explicit attributes; current SQLite + scoring approach
  is sufficient.

---

## R2: Allergen Pre-Filtering Strategy

**Decision**: Apply allergen pre-filtering at the dish level inside
`get_candidate_dishes()`, using the existing `is_dish_safe_for_person()` helper
from `validation.py`.

**Rationale**: The `is_dish_safe_for_person()` function (validation.py:39-67)
already implements the dual-check pattern (attribute flag AND allergen list)
that the constitution mandates. Reusing it in retrieval avoids duplicating
safety-critical logic.

**Approach**: After fetching dishes from DB, iterate and exclude any dish that
fails `is_dish_safe_for_person()` for ALL group members. A dish only needs to
be safe for at least one person to remain in the candidate set (the solver
assigns specific dishes to specific people).

Correction: For shared items (sides/drinks/desserts), the dish must be safe
for ALL members. For mains, it only needs to be safe for at least one person.
This matches the solver's existing logic (basket_solver.py).

**Alternatives considered**:
- SQL-level allergen filtering via `WHERE allergens NOT LIKE '%gluten%'`:
  Rejected — allergens are stored as JSON arrays, making SQL pattern matching
  fragile and error-prone. Python-level filtering with Pydantic models is safer.

---

## R3: Dietary Coverage Boost Scoring

**Decision**: Add a dietary coverage bonus to `_rank_restaurants()` that counts
diet-compatible mains per restaurant and adds a weighted score using
`settings.DIET_COVERAGE_WEIGHT`.

**Rationale**: Per clarification session, this is a soft boost only — restaurants
are never hard-excluded based on dietary coverage. The bonus ensures diet-rich
restaurants rank higher, reducing solver infeasibility without over-filtering.

**Formula**:
```
diet_bonus = (count of compatible mains / total mains) * DIET_COVERAGE_WEIGHT * diet_demand_ratio
```
Where `diet_demand_ratio = count_of_people_with_diet / group_size`.

This requires a lightweight query per restaurant to count diet-compatible mains.
Can be batched into a single SQL query across all candidate restaurants.

**Alternatives considered**:
- Hard threshold (require ≥ N compatible mains): Rejected per clarification.
- Pre-fetching all dishes to count: Viable but wasteful — a COUNT query is cheaper.

---

## R4: Restaurant Metadata Caching in Graph State

**Decision**: Have `retrieve_candidates_node()` populate `restaurant_meta` in
the returned state dict, eliminating the second `MenuStore` connection in
`solve_basket_node()`.

**Rationale**: `GraphState` already has a `restaurant_meta: dict[str, Restaurant] | None`
field (state.py:22). The retrieval node already has access to restaurant data
during ranking. Populating this field is trivial and eliminates the redundant
DB connection at build_graph.py:100-104.

**Change in solver node**: `solve_basket_node()` reads `state.get("restaurant_meta")`
instead of opening a new `MenuStore` connection. Fallback to empty dict if not
present (backward compatibility).

---

## R5: Structured Error Classification

**Decision**: Replace the generic `except Exception` in `retrieve_candidates_node()`
with specific exception handling for `FileNotFoundError`, `sqlite3.OperationalError`,
and `sqlite3.DatabaseError`.

**Diagnostic reason codes for zero-candidate results**:
- `no_open_restaurants` — all restaurants have `open_now=False`
- `all_restaurants_exceed_budget` — every restaurant's `min_order > total_budget`
- `no_allergen_safe_dishes` — allergen pre-filtering removed all candidates
- `no_matching_restaurants` — ranking produced results but dish query returned empty
- `database_not_found` — DB file missing
- `database_error` — connection or query failure

**Rationale**: These codes map directly to actionable user feedback in the
explain node and align with the existing `InfeasibleResult.reason_codes` pattern.

---

## R6: Database Query Optimization

**Decision**: Replace `get_all_restaurants()` in `_rank_restaurants()` with a
filtered query: `SELECT * FROM restaurants WHERE open_now = 1`.

**Additional filter**: Exclude restaurants where `min_order > total_budget`
directly in SQL: `AND min_order <= ?`.

**Rationale**: Moves filtering from Python to SQL, reducing memory usage and
improving latency for large databases. The existing SQLite schema already has
these columns — no schema changes needed.

**Note**: No new indexes are being added (out of scope per clarification).
The `WHERE open_now = 1 AND min_order <= ?` filter is efficient enough for
the target scale (≤500 restaurants) without indexes.
