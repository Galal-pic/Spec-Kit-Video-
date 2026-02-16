# Tasks: Fix Retrieval Node

**Input**: Design documents from `/specs/001-fix-retrieval-node/`
**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Included — US4 explicitly requires a comprehensive test suite (FR-013, SC-005).

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Phase 1: Setup

**Purpose**: Create test fixtures and import foundation needed for all stories

- [x] T001 [P] Add retrieval-specific test fixtures to tests/conftest.py: create fixtures for restaurants with known cuisine/diet/allergen distributions (3+ restaurants with varying vegetarian main counts, known allergen dishes, different min_order values, open/closed states) for deterministic ranking verification
- [x] T002 [P] Create empty test file tests/test_retrieval.py with test class stubs: `TestRankRestaurants`, `TestAllergenFiltering`, `TestDietaryCoverageBoost`, `TestConfigIntegration`, `TestDiagnostics`, `TestErrorClassification`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core changes that MUST be complete before ANY user story can be implemented

**CRITICAL**: No user story work can begin until this phase is complete

- [x] T003 Import `settings` from `basket_reco.config` in basket_reco/db/menu_store.py and import `is_dish_safe_for_person` from `basket_reco.utils.validation`. Add `SPICY_MATCH_BONUS: int = int(os.getenv("SPICY_MATCH_BONUS", "10"))` to `basket_reco/config.py` Settings class (after TAG_MATCH_BONUS)
- [x] T004 Add a new private method `_get_open_restaurants_within_budget()` in basket_reco/db/menu_store.py that runs `SELECT * FROM restaurants WHERE open_now = 1 AND min_order <= ?` with `request.total_budget` as parameter, returning `list[Restaurant]`. This replaces the `get_all_restaurants()` call + Python filtering in `_rank_restaurants()` (FR-008, FR-006)
- [x] T005 Add import for `sqlite3` exceptions and `settings` in basket_reco/graph/build_graph.py (needed for error classification and config reads)

**Checkpoint**: Foundation ready — user story implementation can now begin

---

## Phase 3: User Story 1 - Accurate Candidate Retrieval for Dietary Groups (Priority: P1)

**Goal**: Enhance ranking algorithm with dietary coverage boost, spicy/tag matching, allergen pre-filtering, and score logging so the solver receives well-matched candidates.

**Independent Test**: Submit request with 3 vegans, budget 500 EGP. Verify candidate set contains enough vegan mains from diet-compatible restaurants.

### Implementation for User Story 1

- [x] T006 [US1] Replace `get_all_restaurants()` call in `_rank_restaurants()` with `_get_open_restaurants_within_budget()` in basket_reco/db/menu_store.py. Remove the Python-side `open_now` filtering. Add diagnostic tracking: if result is empty, record reason (`no_open_restaurants` or `all_restaurants_exceed_budget`) (FR-008, FR-006, FR-009)
- [x] T007 [US1] Add spicy preference scoring to `_rank_restaurants()` in basket_reco/db/menu_store.py: if `request.soft_preferences.spicy_preference` is set, query average spicy_level for each candidate restaurant's dishes and add `settings.SPICY_MATCH_BONUS` when the average matches the preference (within ±1 level) (FR-004)
- [x] T008 [US1] Add style tag matching to `_rank_restaurants()` in basket_reco/db/menu_store.py: if `request.soft_preferences.style_tags` is set, query dish tags for each candidate restaurant and add `settings.TAG_MATCH_BONUS` per matching tag (FR-004)
- [x] T009 [US1] Add dietary coverage bonus to `_rank_restaurants()` in basket_reco/db/menu_store.py: extract diet demands from `request.people`, compute `diet_demand_ratio = count_with_diet / group_size`, query count of compatible mains per restaurant, compute `diet_bonus = (compatible_mains / total_mains) * settings.DIET_COVERAGE_WEIGHT * diet_demand_ratio`. Add bonus to restaurant score. No hard exclusion (FR-005)
- [x] T010 [US1] Deduplicate `soft_preferences.cuisines` before scoring in `_rank_restaurants()` in basket_reco/db/menu_store.py: convert to a set before the membership check to prevent duplicate cuisines from inflating scores (edge case from spec)
- [x] T011 [US1] Add DEBUG logging of per-restaurant score breakdown in `_rank_restaurants()` in basket_reco/db/menu_store.py: log restaurant name, cuisine_bonus, delivery_penalty, price_tier_penalty, diet_coverage_bonus, tag_match_bonus, and final composite score for each scored restaurant (FR-012)
- [x] T012 [US1] Implement allergen pre-filtering in `get_candidate_dishes()` in basket_reco/db/menu_store.py: after fetching dishes, use `is_dish_safe_for_person()` from `validation.py` to filter. For shared items (sides/drinks/desserts), dish must be safe for ALL group members. For mains, dish must be safe for at least one person. Gate behind `settings.ALLERGEN_FILTER_ENABLED` (FR-003). Remove the existing no-op `pass` block (lines 100-104). If filtering removes all dishes, return empty list (caller handles diagnostic)
- [x] T013 [US1] Enforce `settings.MAX_CANDIDATES` limit in `get_candidate_dishes()` in basket_reco/db/menu_store.py: after allergen filtering, truncate the dish list (already sorted by popularity DESC) to `settings.MAX_CANDIDATES` (FR-002)

**Checkpoint**: Ranking algorithm now uses all soft preferences, dietary coverage boost, allergen pre-filtering, and candidate limits. `_rank_restaurants()` and `get_candidate_dishes()` are complete.

---

## Phase 4: User Story 2 - Configuration-Driven Retrieval Behavior (Priority: P2)

**Goal**: Wire all 5 config variables so the retrieval node respects `settings.TOP_K_RESTAURANTS`, `settings.MAX_CANDIDATES`, `settings.DIET_COVERAGE_WEIGHT`, `settings.TAG_MATCH_BONUS`, and `settings.ALLERGEN_FILTER_ENABLED` at runtime.

**Independent Test**: Set `TOP_K_RESTAURANTS=3` and `MAX_CANDIDATES=50`, submit request, verify at most 50 dishes from at most 3 restaurants.

### Implementation for User Story 2

- [x] T014 [US2] Update `get_candidate_dishes()` in basket_reco/db/menu_store.py to read `settings.TOP_K_RESTAURANTS` internally instead of using the `top_k_restaurants` parameter. Keep the parameter in the signature for backward compatibility but use `settings.TOP_K_RESTAURANTS` as the effective value passed to `_rank_restaurants()` (FR-001, FR-011)
- [x] T015 [US2] Update `retrieve_candidates_node()` in basket_reco/graph/build_graph.py to remove the hardcoded `top_k_restaurants=10` argument from the `store.get_candidate_dishes(request, top_k_restaurants=10)` call — let it use the default, which now reads from settings (FR-001)
- [x] T016 [US2] Update `run_graph_offline()` in basket_reco/graph/build_graph.py to remove the hardcoded `top_k_restaurants=10` argument from the `store.get_candidate_dishes(request, top_k_restaurants=10)` call (FR-001)

**Checkpoint**: All 5 config variables are read and respected. Config changes via env vars take effect without code changes.

---

## Phase 5: User Story 3 - Efficient and Resilient Retrieval (Priority: P3)

**Goal**: Eliminate redundant DB connections, cache restaurant metadata in graph state, add structured error diagnostics with specific reason codes.

**Independent Test**: Verify retrieval opens only one DB connection, solver reads cached metadata, and error responses include specific diagnostic codes.

### Implementation for User Story 3

- [x] T017 [US3] Update `retrieve_candidates_node()` in basket_reco/graph/build_graph.py to populate `restaurant_meta` in the returned state dict. After calling `store.get_candidate_dishes()`, call `store.get_restaurant_metadata()` within the same `MenuStore` context manager and include the result in the return dict as `"restaurant_meta": restaurant_meta` (FR-007)
- [x] T018 [US3] Update `solve_basket_node()` in basket_reco/graph/build_graph.py to read `restaurant_meta = state.get("restaurant_meta") or {}` from state instead of opening a second `MenuStore` connection. Remove the `with MenuStore(db_path) as store:` block that calls `get_restaurant_metadata()` (lines 100-104). Keep fallback to empty dict for backward compatibility (FR-007)
- [x] T019 [US3] Update `run_graph_offline()` in basket_reco/graph/build_graph.py to use a single `MenuStore` connection for both `get_candidate_dishes()` and `get_restaurant_metadata()`. Remove the second `with MenuStore(db_path) as store:` block (lines 304-306). Pass `restaurant_meta` through the return dict (FR-007)
- [x] T020 [US3] Add structured zero-candidate diagnostics in `retrieve_candidates_node()` in basket_reco/graph/build_graph.py: when `candidates` is empty, inspect why and set a specific diagnostic reason code in the error field. Reason codes: `no_open_restaurants`, `all_restaurants_exceed_budget`, `no_allergen_safe_dishes`, `no_matching_restaurants`. Log the diagnostic at INFO level (FR-009, FR-012)
- [x] T021 [US3] Replace generic `except Exception` in `retrieve_candidates_node()` in basket_reco/graph/build_graph.py with specific handlers: `FileNotFoundError` → `"database_not_found: {path}"`, `sqlite3.OperationalError` → `"database_error: {details}"`, `sqlite3.DatabaseError` → `"database_error: {details}"`. Keep a final `except Exception` as a last-resort catch with full traceback in debug (FR-010)
- [x] T022 [US3] Add edge case handling in `retrieve_candidates_node()` in basket_reco/graph/build_graph.py: if `request.group_size == 0` or `request.total_budget <= 0`, return empty candidates with a descriptive diagnostic rather than proceeding to DB queries (edge case from spec)

**Checkpoint**: Zero redundant DB connections. All error paths return structured diagnostics. Graph state carries restaurant metadata.

---

## Phase 6: User Story 4 - Comprehensive Retrieval Test Coverage (Priority: P4)

**Goal**: Create a test suite with 10+ deterministic test cases covering ranking, filtering, config, diagnostics, and error handling.

**Independent Test**: Run `pytest tests/test_retrieval.py -v` and verify all tests pass.

### Implementation for User Story 4

- [x] T023 [P] [US4] Write `TestRankRestaurants` tests in tests/test_retrieval.py: (1) cuisine-matched restaurant scores higher than unmatched, (2) delivery fee penalty reduces score, (3) price tier penalty applied for tight budgets, (4) duplicate cuisines in preferences don't inflate score, (5) when no restaurant matches requested cuisines, top-K still returns restaurants ranked by other scoring factors
- [x] T024 [P] [US4] Write `TestDietaryCoverageBoost` tests in tests/test_retrieval.py: (1) restaurant with more vegetarian mains scores higher when group has vegetarian members, (2) no restaurant is hard-excluded for lacking vegetarian options, (3) diet_coverage_bonus scales with diet_demand_ratio
- [x] T025 [P] [US4] Write `TestAllergenFiltering` tests in tests/test_retrieval.py: (1) dishes with gluten allergen excluded when group member has gluten allergy (dual-check: flag AND list), (2) shared items (sides) must be safe for ALL members, (3) mains only need to be safe for at least one person, (4) filtering respects ALLERGEN_FILTER_ENABLED toggle
- [x] T026 [P] [US4] Write `TestConfigIntegration` tests in tests/test_retrieval.py: (1) `TOP_K_RESTAURANTS=3` limits to 3 restaurants, (2) `MAX_CANDIDATES=50` truncates dish list, (3) `TAG_MATCH_BONUS=20` applies correct bonus, (4) `DIET_COVERAGE_WEIGHT=30` applies correct weight, (5) `SPICY_MATCH_BONUS=10` applies correct bonus. Use monkeypatch to override settings values
- [x] T027 [P] [US4] Write `TestDiagnostics` tests in tests/test_retrieval.py: (1) all restaurants closed → `no_open_restaurants` diagnostic, (2) all restaurants min_order > budget → `all_restaurants_exceed_budget`, (3) allergen filtering removes all dishes → `no_allergen_safe_dishes`, (4) zero-candidate result always includes diagnostic code
- [x] T028 [P] [US4] Write `TestErrorClassification` tests in tests/test_retrieval.py: (1) missing DB file → `database_not_found` error, (2) corrupted DB → `database_error`, (3) degenerate request (group_size=0) → descriptive diagnostic without crash
- [x] T028b [P] [US4] Write `TestPerformanceAndCaching` tests in tests/test_retrieval.py: (1) generate a 500-restaurant / 5000-dish test DB using `generate(seed=42, num_restaurants=500, dishes_per_restaurant=10)`, run retrieval, assert completes within 2 seconds (SC-003), (2) patch `MenuStore.__init__` to count calls, run `retrieve_candidates_node()` followed by `solve_basket_node()` reading state, assert `MenuStore.__init__` called exactly once per pipeline pass (SC-004)

**Checkpoint**: All user stories now have comprehensive test coverage. `pytest tests/test_retrieval.py -v` passes with 10+ tests.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Validation, cleanup, and regression checks across all stories

- [x] T029 Run `ruff check basket_reco/` and fix any linting violations introduced by changes
- [x] T030 [P] Run `mypy basket_reco/` and fix any type errors introduced by changes
- [x] T031 Run full test suite `pytest -q` to verify no regressions in existing tests (test_solver_constraints.py, test_graph_offline_mock.py, test_e2e_offline.py)
- [x] T032 Run quickstart.md validation script: execute the "Validate After Changes" commands from specs/001-fix-retrieval-node/quickstart.md to confirm config integration and full pipeline work end-to-end

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — can start immediately
- **Foundational (Phase 2)**: Depends on Setup completion — BLOCKS all user stories
- **US1 (Phase 3)**: Depends on Foundational. Core ranking and filtering changes.
- **US2 (Phase 4)**: Depends on US1 (config vars used in ranking code written in US1)
- **US3 (Phase 5)**: Depends on Foundational. Can run in parallel with US1/US2 for caching/error tasks (different file: build_graph.py), but diagnostic task T020 depends on US1 (needs to know filter outcomes)
- **US4 (Phase 6)**: Depends on US1 + US2 + US3 (tests verify all behavior)
- **Polish (Phase 7)**: Depends on all user stories complete

### Within Each User Story

- Models before services (N/A — no new models)
- T006 (SQL optimization) before T007-T009 (scoring changes depend on new query method)
- T012 (allergen filtering) before T013 (MAX_CANDIDATES applied after filtering)
- T017 (populate restaurant_meta) before T018 (solver reads from state)
- All T023-T028 test tasks are independent and can run in parallel

### Parallel Opportunities

- T001 and T002 (Setup phase): different files, can run in parallel
- T003 and T005 (Foundational): different files, can run in parallel
- T007, T008, T009 (ranking scoring): same file but additive code blocks, logically parallelizable
- T017-T022 (US3): T017-T019 (caching) can run before T020-T022 (diagnostics)
- T023-T028 (US4): ALL test tasks can run in parallel (independent test classes)
- T029 and T030 (Polish): different tools, can run in parallel

---

## Parallel Example: User Story 4

```bash
# Launch all test class implementations in parallel:
Task: "Write TestRankRestaurants tests in tests/test_retrieval.py"
Task: "Write TestDietaryCoverageBoost tests in tests/test_retrieval.py"
Task: "Write TestAllergenFiltering tests in tests/test_retrieval.py"
Task: "Write TestConfigIntegration tests in tests/test_retrieval.py"
Task: "Write TestDiagnostics tests in tests/test_retrieval.py"
Task: "Write TestErrorClassification tests in tests/test_retrieval.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (fixtures)
2. Complete Phase 2: Foundational (imports, SQL method)
3. Complete Phase 3: User Story 1 (ranking + filtering)
4. **STOP and VALIDATE**: Run existing tests + manual verification
5. The solver now gets better candidates — measurable improvement

### Incremental Delivery

1. Setup + Foundational → Foundation ready
2. Add US1 (ranking + filtering) → Test manually → Solver gets better candidates
3. Add US2 (config integration) → Test with env vars → Operators can tune behavior
4. Add US3 (caching + diagnostics) → Test error paths → Faster, more resilient
5. Add US4 (test suite) → Run `pytest tests/test_retrieval.py -v` → Full coverage
6. Polish → Lint + type check + regression → Ready for merge

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to specific user story for traceability
- Each user story should be independently completable and testable
- Commit after each task or logical group
- Stop at any checkpoint to validate story independently
- Avoid: vague tasks, same file conflicts, cross-story dependencies that break independence
- All 5 config variables: `TOP_K_RESTAURANTS`, `MAX_CANDIDATES`, `DIET_COVERAGE_WEIGHT`, `TAG_MATCH_BONUS`, `ALLERGEN_FILTER_ENABLED`
- Method signatures for `get_candidate_dishes()` and `_rank_restaurants()` must NOT change (FR-011)
