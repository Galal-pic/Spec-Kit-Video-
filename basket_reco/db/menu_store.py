"""SQLite-backed menu store for querying restaurants and dishes."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from basket_reco.config import settings
from basket_reco.schemas import Dish, DishCategory, GroupMealRequest, Restaurant
from basket_reco.utils.logging import get_logger
from basket_reco.utils.validation import is_dish_safe_for_person

log = get_logger(__name__)


class MenuStore:
    """Read-only interface to the menu SQLite database."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database not found: {self.db_path}")
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> MenuStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Restaurant queries
    # ------------------------------------------------------------------

    def get_restaurant(self, restaurant_id: str) -> Restaurant | None:
        row = self._conn.execute(
            "SELECT * FROM restaurants WHERE restaurant_id = ?", (restaurant_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row_to_restaurant(row)

    def get_all_restaurants(self) -> list[Restaurant]:
        rows = self._conn.execute("SELECT * FROM restaurants").fetchall()
        return [self._row_to_restaurant(r) for r in rows]

    def _get_open_restaurants_within_budget(
        self, total_budget: int
    ) -> list[Restaurant]:
        """Get restaurants that are open and have min_order <= budget.

        This replaces the get_all_restaurants() call + Python filtering in
        _rank_restaurants(), moving the filter to SQL for efficiency.
        """
        rows = self._conn.execute(
            "SELECT * FROM restaurants WHERE open_now = 1 AND min_order <= ?",
            (total_budget,),
        ).fetchall()
        return [self._row_to_restaurant(r) for r in rows]

    def get_restaurants_by_cuisine(self, cuisines: list[str]) -> list[Restaurant]:
        placeholders = ",".join("?" for _ in cuisines)
        rows = self._conn.execute(
            f"SELECT * FROM restaurants WHERE cuisine IN ({placeholders})", cuisines
        ).fetchall()
        return [self._row_to_restaurant(r) for r in rows]

    # ------------------------------------------------------------------
    # Dish queries
    # ------------------------------------------------------------------

    def get_dishes_for_restaurant(self, restaurant_id: str) -> list[Dish]:
        rows = self._conn.execute(
            """SELECT d.*, r.name as restaurant_name
               FROM dishes d JOIN restaurants r USING(restaurant_id)
               WHERE d.restaurant_id = ?""",
            (restaurant_id,),
        ).fetchall()
        return [self._row_to_dish(r) for r in rows]

    def get_candidate_dishes(
        self,
        request: GroupMealRequest,
        top_k_restaurants: int = 10,
    ) -> list[Dish]:
        """Retrieve candidate dishes matching the request constraints.

        Strategy:
        - If prefer_single_restaurant: pick top K restaurants, fetch all their dishes
        - Else: fetch dishes across all restaurants
        - Filter by allergen-known requirement
        """
        restaurants = self._rank_restaurants(request, settings.TOP_K_RESTAURANTS)
        if not restaurants:
            log.warning("No restaurants matched the filters")
            return []

        rest_ids = [r.restaurant_id for r in restaurants]
        placeholders = ",".join("?" for _ in rest_ids)

        query = f"""
            SELECT d.*, r.name as restaurant_name
            FROM dishes d
            JOIN restaurants r USING(restaurant_id)
            WHERE d.restaurant_id IN ({placeholders})
            ORDER BY d.popularity DESC
        """
        rows = self._conn.execute(query, rest_ids).fetchall()
        dishes = [self._row_to_dish(r) for r in rows]

        # Allergen pre-filtering (T012)
        if settings.ALLERGEN_FILTER_ENABLED:
            dishes = self._filter_dishes_by_allergens(dishes, request)

        # Enforce MAX_CANDIDATES limit (T013)
        if len(dishes) > settings.MAX_CANDIDATES:
            original_count = len(dishes)
            dishes = dishes[:settings.MAX_CANDIDATES]
            log.debug(
                "Truncated dishes from %d to %d (MAX_CANDIDATES)",
                original_count,
                settings.MAX_CANDIDATES,
            )

        log.info(
            "Retrieved %d candidate dishes from %d restaurants",
            len(dishes),
            len(restaurants),
        )
        return dishes

    def _filter_dishes_by_allergens(
        self, dishes: list[Dish], request: GroupMealRequest
    ) -> list[Dish]:
        """Filter dishes based on group member allergens.

        For shared items (sides/drinks/desserts): dish must be safe for ALL group members.
        For mains: dish must be safe for at least one person.
        """
        filtered_dishes = []
        for dish in dishes:
            if dish.category in [DishCategory.SIDE, DishCategory.DRINK, DishCategory.DESSERT]:
                # Shared items - must be safe for ALL members
                safe_for_all = all(
                    is_dish_safe_for_person(
                        dish.allergens,
                        dish.gluten_free,
                        dish.vegetarian,
                        dish.vegan,
                        person.diet,
                        person.avoid_allergens,
                        person.strict_gluten_allergy,
                    )
                    for person in request.people
                )
                if safe_for_all:
                    filtered_dishes.append(dish)
            else:
                # Mains - must be safe for at least one person
                safe_for_any = any(
                    is_dish_safe_for_person(
                        dish.allergens,
                        dish.gluten_free,
                        dish.vegetarian,
                        dish.vegan,
                        person.diet,
                        person.avoid_allergens,
                        person.strict_gluten_allergy,
                    )
                    for person in request.people
                )
                if safe_for_any:
                    filtered_dishes.append(dish)

        if len(filtered_dishes) == 0 and len(dishes) > 0:
            log.debug("Allergen filtering removed all dishes")

        return filtered_dishes

    def get_restaurant_metadata(self, restaurant_ids: list[str]) -> dict[str, Restaurant]:
        """Return restaurant metadata keyed by restaurant_id."""
        if not restaurant_ids:
            return {}
        placeholders = ",".join("?" for _ in restaurant_ids)
        rows = self._conn.execute(
            f"SELECT * FROM restaurants WHERE restaurant_id IN ({placeholders})",
            restaurant_ids,
        ).fetchall()
        return {r["restaurant_id"]: self._row_to_restaurant(r) for r in rows}

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _rank_restaurants(
        self, request: GroupMealRequest, top_k: int
    ) -> list[Restaurant]:
        """Rank restaurants by soft preference match."""
        # Use SQL-filtered restaurants (open + budget filter)
        candidates = self._get_open_restaurants_within_budget(request.total_budget)

        # Diagnostic tracking for zero candidates
        if not candidates:
            # Check if it's due to no open restaurants or all exceed budget
            all_restaurants = self.get_all_restaurants()
            open_restaurants = [r for r in all_restaurants if r.open_now]
            if not open_restaurants:
                log.debug("No open restaurants available")
            else:
                log.debug(
                    "All open restaurants exceed budget (min_order > %d)",
                    request.total_budget,
                )
            return []

        # Score by soft preferences
        scored: list[tuple[float, Restaurant]] = []
        for r in candidates:
            score = 0.0
            prefs = request.soft_preferences

            # Cuisine bonus (T010: deduplicate cuisines)
            if prefs.cuisines:
                unique_cuisines = {c.lower() for c in prefs.cuisines}
                if r.cuisine.lower() in unique_cuisines:
                    score += 50

            # Prefer cheaper delivery
            score -= r.delivery_fee * 0.5

            # Prefer lower price tier if budget is tight
            if request.total_budget < 300:
                score -= r.price_tier * 10

            # Spicy preference bonus (T007)
            if prefs.spicy_preference is not None:
                avg_spicy = self._get_avg_spicy_level(r.restaurant_id)
                if abs(avg_spicy - prefs.spicy_preference) <= 1:
                    score += settings.SPICY_MATCH_BONUS

            # Style tag matching bonus (T008)
            if prefs.style_tags:
                restaurant_tags = self._get_restaurant_tags(r.restaurant_id)
                matching_tags = set(prefs.style_tags) & set(restaurant_tags)
                score += len(matching_tags) * settings.TAG_MATCH_BONUS

            # Dietary coverage bonus (T009)
            diet_bonus = self._compute_diet_coverage_bonus(r.restaurant_id, request)
            score += diet_bonus

            # DEBUG logging (T011)
            log.debug(
                "Restaurant '%s': cuisine_bonus=%.1f, delivery_penalty=%.1f, "
                "price_tier_penalty=%.1f, diet_coverage_bonus=%.1f, "
                "tag_match_bonus=%.1f, final_score=%.1f",
                r.name,
                50.0 if (prefs.cuisines and r.cuisine.lower() in {c.lower() for c in prefs.cuisines}) else 0.0,
                -r.delivery_fee * 0.5,
                -r.price_tier * 10 if request.total_budget < 300 else 0.0,
                diet_bonus,
                len(matching_tags) * settings.TAG_MATCH_BONUS if prefs.style_tags else 0.0,
                score,
            )

            scored.append((score, r))

        scored.sort(key=lambda x: x[0], reverse=True)
        # Attach score to each restaurant for testing
        result = []
        for score, r in scored[:top_k]:
            # Create a new Restaurant instance with score
            scored_restaurant = r.model_copy(update={'score': score})
            result.append(scored_restaurant)
        return result

    def _get_avg_spicy_level(self, restaurant_id: str) -> float:
        """Get average spicy level for dishes at a restaurant."""
        row = self._conn.execute(
            "SELECT AVG(spicy_level) as avg_spicy FROM dishes WHERE restaurant_id = ?",
            (restaurant_id,),
        ).fetchone()
        return float(row["avg_spicy"]) if row and row["avg_spicy"] else 0.0

    def _get_restaurant_tags(self, restaurant_id: str) -> list[str]:
        """Get all unique tags for dishes at a restaurant."""
        rows = self._conn.execute(
            "SELECT tags FROM dishes WHERE restaurant_id = ?",
            (restaurant_id,),
        ).fetchall()
        all_tags = []
        for row in rows:
            tags_raw = row["tags"]
            if tags_raw:
                all_tags.extend(json.loads(tags_raw))
        return list(set(all_tags))

    def _compute_diet_coverage_bonus(
        self, restaurant_id: str, request: GroupMealRequest
    ) -> float:
        """Compute dietary coverage bonus for a restaurant."""
        # Extract diet demands from request.people
        diet_counts: dict[str, int] = {}
        for person in request.people:
            if person.diet:
                diet_counts[person.diet.value] = diet_counts.get(person.diet.value, 0) + 1

        if not diet_counts:
            return 0.0

        # Compute diet demand ratio
        diet_demand_ratio = sum(diet_counts.values()) / request.group_size

        # Query count of compatible mains per restaurant
        compatible_mains = 0
        total_mains = 0

        for diet_type, count in diet_counts.items():
            # Count mains compatible with this diet
            if diet_type == "vegetarian":
                rows = self._conn.execute(
                    "SELECT COUNT(*) as count FROM dishes WHERE restaurant_id = ? AND category = 'main' AND vegetarian = 1",
                    (restaurant_id,),
                ).fetchone()
            elif diet_type == "vegan":
                rows = self._conn.execute(
                    "SELECT COUNT(*) as count FROM dishes WHERE restaurant_id = ? AND category = 'main' AND vegan = 1",
                    (restaurant_id,),
                ).fetchone()
            else:
                # For other diets, count all mains
                rows = self._conn.execute(
                    "SELECT COUNT(*) as count FROM dishes WHERE restaurant_id = ? AND category = 'main'",
                    (restaurant_id,),
                ).fetchone()

            compatible_mains += rows["count"] if rows else 0

        # Get total mains count
        total_rows = self._conn.execute(
            "SELECT COUNT(*) as count FROM dishes WHERE restaurant_id = ? AND category = 'main'",
            (restaurant_id,),
        ).fetchone()
        total_mains = total_rows["count"] if total_rows else 1

        # Compute bonus
        if total_mains == 0:
            return 0.0

        coverage_ratio = compatible_mains / total_mains
        diet_bonus = coverage_ratio * settings.DIET_COVERAGE_WEIGHT * diet_demand_ratio
        return diet_bonus

    @staticmethod
    def _row_to_restaurant(row: sqlite3.Row) -> Restaurant:
        return Restaurant(
            restaurant_id=row["restaurant_id"],
            name=row["name"],
            cuisine=row["cuisine"],
            price_tier=row["price_tier"],
            min_order=row["min_order"],
            delivery_fee=row["delivery_fee"],
            avg_delivery_mins=row["avg_delivery_mins"],
            open_now=bool(row["open_now"]),
        )

    @staticmethod
    def _row_to_dish(row: sqlite3.Row) -> Dish:
        allergens_raw = row["allergens"]
        tags_raw = row["tags"]
        return Dish(
            dish_id=row["dish_id"],
            restaurant_id=row["restaurant_id"],
            restaurant_name=row["restaurant_name"] if "restaurant_name" in row.keys() else "",
            name=row["name"],
            category=DishCategory(row["category"]),
            price=row["price"],
            vegetarian=bool(row["vegetarian"]),
            vegan=bool(row["vegan"]),
            gluten_free=bool(row["gluten_free"]),
            allergens=json.loads(allergens_raw) if allergens_raw else [],
            spicy_level=row["spicy_level"],
            calories=row["calories"],
            popularity=row["popularity"],
            tags=json.loads(tags_raw) if tags_raw else [],
        )
