# Retrieval Node Internal Contract

**Branch**: `001-fix-retrieval-node` | **Date**: 2026-02-15

This document defines the internal contracts between the retrieval node
and its consumers (solver node, offline runner).

## 1. retrieve_candidates_node() Contract

**Location**: `basket_reco/graph/build_graph.py`

### Input (from GraphState)

| Field   | Type                    | Required | Description                |
|---------|-------------------------|----------|----------------------------|
| request | GroupMealRequest / None | Yes      | Parsed meal request        |
| debug   | dict[str, Any]          | Yes      | Must contain `db_path`     |

### Output (partial GraphState update)

| Field           | Type                          | Always Set | Description                      |
|-----------------|-------------------------------|------------|----------------------------------|
| candidates      | list[Dish]                    | Yes        | Filtered, bounded candidate list |
| restaurant_meta | dict[str, Restaurant] / None  | Yes        | Cached metadata for solver       |
| debug           | dict[str, Any]                | Yes        | Enriched with retrieval stats    |
| error           | str / None                    | On failure | Diagnostic reason code           |

### Debug Fields Added

| Key                     | Type       | Description                          |
|-------------------------|------------|--------------------------------------|
| candidate_count         | int        | Number of dishes returned            |
| candidate_restaurants   | list[str]  | Unique restaurant IDs in candidates  |
| retrieval_diagnostic    | str / None | Reason code if zero candidates       |

### Error Behavior

| Condition                   | candidates | error                            |
|-----------------------------|------------|----------------------------------|
| request is None             | []         | "No request parsed"              |
| DB file missing             | []         | "database_not_found: {path}"     |
| DB connection/query error   | []         | "database_error: {details}"      |
| No open restaurants         | []         | "no_open_restaurants"            |
| All min_order > budget      | []         | "all_restaurants_exceed_budget"  |
| Allergen filter removes all | []         | "no_allergen_safe_dishes"        |

---

## 2. get_candidate_dishes() Contract

**Location**: `basket_reco/db/menu_store.py`

### Signature (UNCHANGED)

```python
def get_candidate_dishes(
    self,
    request: GroupMealRequest,
    top_k_restaurants: int = 10,
) -> list[Dish]:
```

### Behavioral Changes

| Aspect              | Before                        | After                                    |
|---------------------|-------------------------------|------------------------------------------|
| top_k source        | Uses `top_k_restaurants` param | Reads `settings.TOP_K_RESTAURANTS`       |
| Candidate limit     | Unbounded                     | Truncated to `settings.MAX_CANDIDATES`   |
| Allergen filtering  | No-op (pass statement)        | Filters using `is_dish_safe_for_person()`|
| Return diagnostics  | None (empty list)             | Raises descriptive exceptions for caller |

### Post-conditions

- `len(result) <= settings.MAX_CANDIDATES`
- All returned dishes belong to restaurants in the top-K ranked set
- If `ALLERGEN_FILTER_ENABLED`: no dish contains allergens listed in
  any group member's `avoid_allergens` (for shared items) or is unsafe
  for all members (for mains)
- Dishes ordered by `popularity DESC`

---

## 3. _rank_restaurants() Contract

**Location**: `basket_reco/db/menu_store.py`

### Signature (UNCHANGED)

```python
def _rank_restaurants(
    self, request: GroupMealRequest, top_k: int
) -> list[Restaurant]:
```

### Behavioral Changes

| Aspect              | Before                                 | After                                         |
|---------------------|----------------------------------------|-----------------------------------------------|
| Restaurant source   | `get_all_restaurants()` (full scan)    | Filtered SQL query (open + budget filter)     |
| Cuisine bonus       | Hardcoded +50                          | Hardcoded +50 (unchanged)                     |
| Spicy preference    | Ignored                                | Matched against restaurant avg spicy level    |
| Style tags          | Ignored                                | `TAG_MATCH_BONUS` per matching tag            |
| Diet coverage       | Not computed                           | `DIET_COVERAGE_WEIGHT` * coverage ratio       |
| min_order filter    | Not applied                            | Excluded in SQL: `min_order <= total_budget`  |
| Score logging       | None                                   | DEBUG log per restaurant with score breakdown |

### Post-conditions

- All returned restaurants have `open_now = True`
- All returned restaurants have `min_order <= request.total_budget`
- Results ordered by composite score descending
- `len(result) <= top_k`

---

## 4. solve_basket_node() Changes (Consumer)

**Location**: `basket_reco/graph/build_graph.py`

### Before

```python
# Opens second MenuStore connection
rest_ids = list({d.restaurant_id for d in candidates})
with MenuStore(db_path) as store:
    restaurant_meta = store.get_restaurant_metadata(rest_ids)
```

### After

```python
# Reads from state (populated by retrieval node)
restaurant_meta = state.get("restaurant_meta") or {}
```

No signature changes. Falls back to empty dict if `restaurant_meta`
is not in state (backward compatible).

---

## 5. run_graph_offline() Changes

**Location**: `basket_reco/graph/build_graph.py`

### Before

Opens two separate `MenuStore` connections:
1. `get_candidate_dishes()` (line 291-292)
2. `get_restaurant_metadata()` (line 305-306)

### After

Opens one `MenuStore` connection, calls both methods, passes
`restaurant_meta` through the return dict alongside `candidates`.
