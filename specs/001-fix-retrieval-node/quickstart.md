# Quickstart: Fix Retrieval Node

**Branch**: `001-fix-retrieval-node` | **Date**: 2026-02-15

## Prerequisites

```bash
# Activate virtual environment
source .venv/bin/activate  # Linux/Mac
.venv\Scripts\activate     # Windows

# Install in dev mode
pip install -e ".[dev]"

# Generate test database (if not present)
python -m basket_reco.data.generate_synth_data --seed 42 --output ./menu.db
```

## Files to Modify

| File | Changes |
|------|---------|
| `basket_reco/db/menu_store.py` | Ranking algorithm, allergen filtering, config integration, SQL optimization, diagnostics |
| `basket_reco/graph/build_graph.py` | Node wiring (restaurant_meta caching, error classification, config reads), offline runner |
| `tests/test_retrieval.py` | New test file: 10+ tests for ranking, filtering, config, diagnostics |
| `tests/conftest.py` | New fixtures for retrieval-specific test scenarios |

## Files NOT Modified (Out of Scope)

- `basket_reco/solver/basket_solver.py`
- `basket_reco/db/models.sql`
- `basket_reco/llm/` (all files)
- `basket_reco/schemas.py`

## Verify Current Behavior (Before Changes)

```bash
# Run existing tests — all must pass before starting
pytest -q

# Verify retrieval config is ignored (observe hardcoded top_k=10)
TOP_K_RESTAURANTS=3 python -c "
from basket_reco.config import settings
print(f'Config TOP_K: {settings.TOP_K_RESTAURANTS}')  # Shows 3
# But retrieval ignores it and uses hardcoded 10
"
```

## Development Workflow

1. **Write tests first** (US4) — create `tests/test_retrieval.py`
2. **Verify tests fail** — confirms tests are testing new behavior
3. **Implement ranking improvements** (US1) — `menu_store.py`
4. **Wire config integration** (US2) — `menu_store.py` + `build_graph.py`
5. **Add caching and error handling** (US3) — `build_graph.py`
6. **Verify all tests pass** — regression check

```bash
# Run only retrieval tests during development
pytest tests/test_retrieval.py -v

# Run full suite after changes
pytest -q

# Lint and type check
ruff check basket_reco/
mypy basket_reco/
```

## Validate After Changes

```bash
# 1. Config integration works
TOP_K_RESTAURANTS=3 MAX_CANDIDATES=50 python -c "
from basket_reco.config import settings
from basket_reco.db.menu_store import MenuStore
from basket_reco.schemas import GroupMealRequest
req = GroupMealRequest(total_budget=400, group_size=1)
with MenuStore('./menu.db') as store:
    dishes = store.get_candidate_dishes(req)
    print(f'Candidates: {len(dishes)} (should be <= 50)')
    rids = set(d.restaurant_id for d in dishes)
    print(f'Restaurants: {len(rids)} (should be <= 3)')
"

# 2. Full pipeline still works
python -c "
from basket_reco.graph.build_graph import run_graph_offline
from basket_reco.schemas import *
req = GroupMealRequest(
    total_budget=400, group_size=4,
    people=[
        PersonConstraint(label='P1', diet=DietType.VEGETARIAN),
        PersonConstraint(label='P2', diet=DietType.VEGETARIAN),
        PersonConstraint(label='P3', strict_gluten_allergy=True, avoid_allergens=['gluten']),
        PersonConstraint(label='P4'),
    ],
    category_plan=CategoryPlan(mains=4, sides=2, drinks=4),
)
result = run_graph_offline(req)
print(result['response_text'][:200])
print(f'Feasible: {result[\"solution\"].feasible}')
"

# 3. All tests pass
pytest -q

# 4. Lint and type check
ruff check basket_reco/ && mypy basket_reco/
```
