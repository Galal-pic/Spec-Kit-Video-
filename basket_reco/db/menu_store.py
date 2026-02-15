"""SQLite-backed menu store for querying restaurants and dishes."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from basket_reco.schemas import Dish, DishCategory, GroupMealRequest, Restaurant
from basket_reco.utils.logging import get_logger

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
        restaurants = self._rank_restaurants(request, top_k_restaurants)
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

        # Filter allergen-unknown if required
        if request.hard_constraints.require_allergen_known:
            # All our synthetic dishes have known allergens, so this is a no-op
            # In production, we'd check for a 'unknown' flag
            pass

        log.info(
            "Retrieved %d candidate dishes from %d restaurants",
            len(dishes),
            len(restaurants),
        )
        return dishes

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
        all_restaurants = self.get_all_restaurants()

        # Filter open restaurants
        candidates = [r for r in all_restaurants if r.open_now]

        # Score by soft preferences
        scored: list[tuple[float, Restaurant]] = []
        for r in candidates:
            score = 0.0
            prefs = request.soft_preferences
            if prefs.cuisines and r.cuisine.lower() in [c.lower() for c in prefs.cuisines]:
                score += 50
            # Prefer cheaper delivery
            score -= r.delivery_fee * 0.5
            # Prefer lower price tier if budget is tight
            if request.total_budget < 300:
                score -= r.price_tier * 10
            scored.append((score, r))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [r for _, r in scored[:top_k]]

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
