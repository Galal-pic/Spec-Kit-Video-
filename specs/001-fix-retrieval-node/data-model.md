# Data Model: Fix Retrieval Node

**Branch**: `001-fix-retrieval-node` | **Date**: 2026-02-15

## Existing Entities (No Changes)

The following entities are used by the retrieval node but are NOT modified
by this feature. Documented here for reference.

### Restaurant (schemas.py:82-90)

| Field             | Type   | Description                  |
|-------------------|--------|------------------------------|
| restaurant_id     | str    | Unique identifier            |
| name              | str    | Display name                 |
| cuisine           | str    | Cuisine type (e.g., Italian) |
| price_tier        | int    | 1-3 price level              |
| min_order         | int    | Minimum order amount (EGP)   |
| delivery_fee      | int    | Delivery fee (EGP)           |
| avg_delivery_mins | int    | Estimated delivery time      |
| open_now          | bool   | Currently accepting orders   |

### Dish (schemas.py:93-107)

| Field           | Type          | Description                    |
|-----------------|---------------|--------------------------------|
| dish_id         | str           | Unique identifier              |
| restaurant_id   | str           | FK to Restaurant               |
| restaurant_name | str           | Denormalized restaurant name   |
| name            | str           | Dish display name              |
| category        | DishCategory  | main/side/drink/dessert        |
| price           | int           | Price in EGP                   |
| vegetarian      | bool          | Vegetarian flag                |
| vegan           | bool          | Vegan flag                     |
| gluten_free     | bool          | Gluten-free flag               |
| allergens       | list[str]     | Known allergens (JSON in DB)   |
| spicy_level     | int           | 0-3 spice scale                |
| calories        | int           | Calorie count                  |
| popularity      | int           | Popularity score (0-100)       |
| tags            | list[str]     | Style tags (JSON in DB)        |

### GroupMealRequest (schemas.py:66-75)

Used as input to retrieval. Key fields consumed by ranking:

| Field                          | Type              | Used By                       |
|--------------------------------|-------------------|-------------------------------|
| total_budget                   | int               | min_order filter, price tier  |
| prefer_single_restaurant       | bool              | Ranking strategy (future)     |
| group_size                     | int               | Diet ratio calculation        |
| people                         | list[PersonConstraint] | Allergen + diet extraction |
| soft_preferences.cuisines      | list[str] or None | Cuisine match bonus           |
| soft_preferences.spicy_preference | int or None    | Spicy match bonus (NEW)       |
| soft_preferences.style_tags    | list[str] or None | Tag match bonus (NEW)         |

### GraphState (state.py:16-26)

Retrieval-relevant fields:

| Field            | Type                           | Set By         |
|------------------|--------------------------------|----------------|
| request          | GroupMealRequest or None        | parse node     |
| candidates       | list[Dish]                     | retrieval node |
| restaurant_meta  | dict[str, Restaurant] or None  | retrieval node (NEW) |
| debug            | dict[str, Any]                 | all nodes      |
| error            | str or None                    | any node       |

**Change**: `restaurant_meta` is currently only populated by the solver node.
After this feature, the retrieval node will populate it, and the solver node
will read it from state instead of querying the DB.

## New Concepts (Internal, No New Schema)

### RestaurantScore (computation model, not persisted)

The ranking algorithm computes a composite score per restaurant:

| Component          | Source                       | Weight/Formula                     |
|--------------------|------------------------------|------------------------------------|
| cuisine_bonus      | soft_preferences.cuisines    | +50 if match (existing)            |
| delivery_penalty   | Restaurant.delivery_fee      | -delivery_fee * 0.5 (existing)     |
| price_tier_penalty | Restaurant.price_tier        | -price_tier * 10 when budget tight (existing) |
| diet_coverage      | Dish counts per restaurant   | ratio * DIET_COVERAGE_WEIGHT (NEW) |
| spicy_match        | soft_preferences.spicy_preference | SPICY_MATCH_BONUS if restaurant avg matches (NEW) |
| tag_match          | soft_preferences.style_tags  | TAG_MATCH_BONUS per matching tag (NEW) |

Score is computed in-memory during ranking and logged at DEBUG level.
Not persisted or returned to the user.

### RetrievalDiagnostic (reason codes, returned in error field)

| Code                          | Trigger                                      |
|-------------------------------|----------------------------------------------|
| no_open_restaurants           | All restaurants have open_now=False           |
| all_restaurants_exceed_budget | Every restaurant min_order > total_budget     |
| no_allergen_safe_dishes       | Allergen filtering removed all candidates     |
| no_matching_restaurants       | Ranking returned restaurants but 0 dishes     |
| database_not_found            | DB file does not exist                        |
| database_error                | SQLite connection or query failure             |

These codes are returned as strings in the `error` field of the state dict.
They align with the existing `InfeasibleResult.reason_codes` pattern.

## State Transitions

The retrieval node is a single-pass function with no internal state machine.
The data flow is:

```
GraphState.request (input)
    │
    ├─► SQL: open restaurants where min_order <= budget
    ├─► Score & rank restaurants (top K per settings)
    ├─► SQL: dishes from top-K restaurants, ordered by popularity
    ├─► Allergen pre-filter (if ALLERGEN_FILTER_ENABLED)
    ├─► Truncate to MAX_CANDIDATES
    │
    ├─► GraphState.candidates (output)
    ├─► GraphState.restaurant_meta (output, cached)
    └─► GraphState.debug (output, enriched)
```

If any step produces zero results, a diagnostic reason code is set
in `GraphState.error` and an empty candidate list is returned.
