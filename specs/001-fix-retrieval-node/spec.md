# Feature Specification: Fix Retrieval Node

**Feature Branch**: `001-fix-retrieval-node`
**Created**: 2026-02-15
**Status**: Draft
**Input**: User description: "Review the LangGraph retrieval node, identify key issues (quality/latency/errors) and their root causes, then propose concrete fixes and implementation steps"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Accurate Candidate Retrieval for Dietary Groups (Priority: P1)

A group coordinator submits a meal request for a mixed-diet group (e.g., 4 people, 2 vegetarian, 1 with gluten allergy). The retrieval node selects candidate restaurants and dishes that are well-matched to the group's dietary composition, so the solver receives a feasible candidate set on the first pass rather than failing due to insufficient diet-compatible options.

**Why this priority**: If retrieval sends diet-irrelevant candidates to the solver, the solver either fails with infeasibility diagnostics or produces suboptimal baskets. This is the most impactful quality issue — it directly determines whether users get a valid recommendation.

**Independent Test**: Submit a request with strict dietary constraints (e.g., 3 vegans, budget 500 EGP). Verify the candidate set contains enough vegan mains from restaurants that can satisfy the constraints, without relying on the solver to compensate.

**Acceptance Scenarios**:

1. **Given** a group with 3 vegetarians out of 4 people, **When** the retrieval node ranks candidates, **Then** restaurants with 3 or more vegetarian mains score higher than those with fewer, but no restaurant is hard-excluded solely for lacking vegetarian options.
2. **Given** a person with a gluten allergy in the group, **When** candidates are retrieved, **Then** dishes with known gluten allergens are excluded from the candidate set before reaching the solver.
3. **Given** the user specifies cuisine preferences (e.g., "Italian"), **When** restaurants are ranked, **Then** restaurants matching the preferred cuisine appear in the top 3 results, and all configured soft preference signals (cuisine, spice level, style tags) contribute to the ranking score.

---

### User Story 2 - Configuration-Driven Retrieval Behavior (Priority: P2)

A system operator adjusts retrieval parameters (top-K restaurants, max candidates, allergen filtering toggle) via environment variables. The retrieval node respects these settings at runtime without code changes, so operators can tune retrieval behavior for different deployment environments (small menu vs. large marketplace).

**Why this priority**: Five configuration variables (`TOP_K_RESTAURANTS`, `MAX_CANDIDATES`, `DIET_COVERAGE_WEIGHT`, `TAG_MATCH_BONUS`, `ALLERGEN_FILTER_ENABLED`) are defined in the config module but are never read by the retrieval layer. This is a correctness bug — the system claims to be configurable but ignores configuration.

**Independent Test**: Set `TOP_K_RESTAURANTS=3` and `MAX_CANDIDATES=50` in the environment, submit a request, and verify the retrieval node returns at most 50 dishes from at most 3 restaurants.

**Acceptance Scenarios**:

1. **Given** `TOP_K_RESTAURANTS` is set to 5, **When** the retrieval node runs, **Then** at most 5 restaurants are selected (not a hardcoded 10).
2. **Given** `MAX_CANDIDATES` is set to 100, **When** candidate dishes are fetched, **Then** at most 100 dishes are returned, prioritized by relevance.
3. **Given** `ALLERGEN_FILTER_ENABLED` is set to true and a person has a nut allergy, **When** candidates are retrieved, **Then** dishes listing nuts as allergens are excluded at the retrieval layer.
4. **Given** `TAG_MATCH_BONUS` is set to 20, **When** a user requests "healthy" food, **Then** dishes tagged "healthy" receive a scoring bonus of 20 in the ranking.

---

### User Story 3 - Efficient and Resilient Retrieval (Priority: P3)

A user submits a request under high load or with a large restaurant database. The retrieval node responds within latency budgets, avoids redundant database queries, and provides clear error diagnostics when issues occur, so users receive timely results or actionable error messages rather than silent failures or timeouts.

**Why this priority**: Current implementation loads all restaurants into memory per request, opens duplicate database connections between retrieval and solver, and catches all exceptions generically. These issues compound under load and make debugging difficult.

**Independent Test**: Simulate a database with 500 restaurants and 5,000 dishes. Verify retrieval completes within the offline-mode latency budget, opens only one database connection per pipeline run, and returns structured error information when the database is unavailable.

**Acceptance Scenarios**:

1. **Given** a database with 500+ restaurants, **When** the retrieval node runs, **Then** restaurant ranking completes without loading all restaurant records into memory (uses filtered queries).
2. **Given** the retrieval node fetches candidates, **When** the solver node needs restaurant metadata, **Then** metadata is available from the graph state (cached from retrieval) without opening a second database connection.
3. **Given** the database file is missing or corrupted, **When** retrieval runs, **Then** the error response includes a specific error category (e.g., "database_not_found", "connection_timeout") rather than a generic "Database error" message.
4. **Given** retrieval produces zero candidates, **When** the result is returned, **Then** it includes a diagnostic reason (e.g., "no_open_restaurants", "no_diet_compatible_restaurants") so the downstream node can provide actionable user feedback.

---

### User Story 4 - Comprehensive Retrieval Test Coverage (Priority: P4)

A developer modifies the retrieval ranking algorithm or filtering logic. The existing test suite catches regressions in restaurant ranking, dietary pre-filtering, allergen exclusion, config integration, and error handling, so defects are caught before merge rather than discovered in production.

**Why this priority**: Currently only 2 basic tests exist for the retrieval node (happy path and no-request). There are no tests for ranking correctness, allergen filtering, config integration, or edge cases. This violates the constitution's Testing Standards principle.

**Independent Test**: Run `pytest tests/test_retrieval.py -v` and verify all ranking, filtering, config, and error scenarios pass with deterministic fixtures.

**Acceptance Scenarios**:

1. **Given** a test database with known restaurant/dish data, **When** ranking tests run, **Then** cuisine-matched restaurants score higher than unmatched ones, and delivery fee penalties are applied correctly.
2. **Given** a test with `TOP_K_RESTAURANTS=3`, **When** the retrieval node runs, **Then** exactly 3 restaurants are returned (config integration test).
3. **Given** a test where all restaurants are closed (`open_now=False`), **When** retrieval runs, **Then** an empty candidate list is returned with a diagnostic reason.
4. **Given** a group with allergen constraints, **When** retrieval filters dishes, **Then** no dish in the result set contains the specified allergens (allergen filtering test).

---

### Out of Scope

- **Solver logic** (`basket_solver.py`): The solver's constraint enforcement, objective function, and infeasibility diagnostics are unchanged. The solver continues to apply its own allergen and dietary checks independently of retrieval pre-filtering.
- **Database schema** (`models.sql`): No table or column changes. No new indexes. Retrieval improvements use existing schema as-is.
- **Parse node** (`build_graph.py` parse logic): No changes to LLM-based or heuristic request parsing.
- **Explain node** (`build_graph.py` explain logic): No changes to response formatting or explanation generation.

### Edge Cases

- What happens when `group_size` is 0 or `category_plan.mains` is 0? The retrieval node must handle degenerate requests gracefully, returning an empty set with a diagnostic rather than crashing.
- How does retrieval behave when a restaurant's `min_order` exceeds the group's `total_budget`? Such restaurants should be excluded during ranking to avoid wasting solver cycles.
- What if all restaurants are closed (`open_now=False` for every record)? Retrieval must return an empty set with a "no_open_restaurants" diagnostic, not a silent empty list.
- What if duplicate cuisine values appear in `soft_preferences.cuisines`? Duplicates must not inflate the ranking score for a restaurant.
- What if `soft_preferences.cuisines` is set but no restaurant matches any cuisine? Retrieval must still return top-K restaurants by other scoring factors rather than an empty set.

## Clarifications

### Session 2026-02-15

- Q: What filtering philosophy should retrieval follow for dietary constraints — hard exclusion, soft ranking boost, or hybrid? → A: Soft boost only. Diet-compatible restaurants receive a ranking score bonus but are never hard-excluded based on dietary coverage. Hard exclusion applies only to allergen safety (FR-003), not dietary preference.
- Q: What should be declared out of scope for this feature? → A: Solver logic, database schema changes, parse node, and explain node are all out of scope. This feature only modifies the retrieval node and its database query layer (menu_store.py retrieval methods).
- Q: Should retrieval log ranking scores and diagnostic metadata for debugging? → A: Yes. Log per-restaurant ranking score breakdowns at DEBUG level and emit diagnostic reason codes at INFO level.
- Q: Should retrieval methods accept new config/dietary parameters explicitly or read config globals internally? → A: Read from the settings module internally. No method signature changes. Dietary group info is already available in the `request` parameter.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The retrieval node MUST read `TOP_K_RESTAURANTS` from the application config instead of using a hardcoded value of 10.
- **FR-002**: The retrieval node MUST enforce the `MAX_CANDIDATES` limit, truncating the dish list (ordered by relevance) when the count exceeds the configured maximum.
- **FR-003**: The retrieval node MUST apply allergen pre-filtering when `ALLERGEN_FILTER_ENABLED` is true, excluding dishes that contain allergens listed in any group member's allergy constraints.
- **FR-004**: The restaurant ranking algorithm MUST incorporate all soft preference signals: cuisine match (fixed +50 bonus), spicy preference (weighted by `SPICY_MATCH_BONUS`), and style tags (weighted by `TAG_MATCH_BONUS`).
- **FR-005**: The restaurant ranking MUST apply a dietary coverage bonus: for groups with dietary requirements (vegetarian, vegan), restaurants offering more diet-compatible mains MUST receive a higher ranking score weighted by `DIET_COVERAGE_WEIGHT`. Restaurants MUST NOT be hard-excluded based on dietary coverage — only allergen safety (FR-003) triggers hard exclusion.
- **FR-006**: The restaurant ranking MUST exclude restaurants whose `min_order` exceeds the group's `total_budget`, since these are guaranteed to be infeasible.
- **FR-007**: The retrieval node MUST populate `restaurant_meta` in the graph state so the solver node can use cached metadata without opening a second database connection.
- **FR-008**: The retrieval node MUST filter restaurants at the database query level (e.g., `WHERE open_now = 1`) instead of loading all restaurants into memory and filtering in application code.
- **FR-009**: When retrieval produces zero candidates, the node MUST return a structured diagnostic reason (e.g., "no_open_restaurants", "no_diet_compatible_restaurants", "all_restaurants_exceed_budget") in the error field.
- **FR-010**: The retrieval node MUST classify database errors into specific categories (file not found, connection error, query error) rather than catching all exceptions generically.
- **FR-011**: The method signatures of `get_candidate_dishes()` and `_rank_restaurants()` MUST NOT change. New configuration values MUST be read from the settings module internally. Dietary group info is already available in the `request` parameter passed to these methods.
- **FR-012**: The retrieval node MUST log per-restaurant ranking score breakdowns (cuisine bonus, delivery fee penalty, price tier adjustment, dietary coverage bonus, tag match bonus) at DEBUG level, and MUST log diagnostic reason codes (e.g., "no_open_restaurants") at INFO level.
- **FR-013**: The retrieval test suite MUST cover: ranking algorithm correctness, allergen pre-filtering, dietary coverage boosting, config integration, empty-result diagnostics, and error classification — with a minimum of 10 test cases.

### Key Entities

- **CandidateSet**: The collection of dishes returned by retrieval, bounded by `MAX_CANDIDATES`, with associated metadata about which restaurants they come from and why they were selected.
- **RestaurantScore**: The computed ranking score for each restaurant, composed of cuisine match bonus, delivery fee penalty, price tier adjustment, dietary coverage weight, and tag match bonus.
- **RetrievalDiagnostic**: A structured reason code explaining why retrieval returned zero or few candidates, enabling the downstream explain node to generate actionable user feedback.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For requests with dietary constraints (vegetarian/vegan groups ≥50%), the solver infeasibility rate due to insufficient diet-compatible candidates drops by at least 50% compared to the current baseline.
- **SC-002**: The retrieval node respects all 5 configuration variables (`TOP_K_RESTAURANTS`, `MAX_CANDIDATES`, `DIET_COVERAGE_WEIGHT`, `TAG_MATCH_BONUS`, `ALLERGEN_FILTER_ENABLED`) — verified by dedicated tests for each.
- **SC-003**: Retrieval completes within 2 seconds in offline mode for databases with up to 500 restaurants and 5,000 dishes.
- **SC-004**: Zero redundant database connections per pipeline run — restaurant metadata is fetched once in retrieval and shared via graph state.
- **SC-005**: The retrieval test suite contains a minimum of 10 test cases covering ranking, filtering, config, diagnostics, and error handling, all passing deterministically without network access.
- **SC-006**: Every zero-candidate result includes a structured diagnostic reason code, eliminating silent empty failures.
