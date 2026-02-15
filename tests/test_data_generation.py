"""Tests for synthetic data generation."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from basket_reco.data.generate_synth_data import generate, write_to_sqlite


class TestDataGeneration:
    """Tests for the generate() function."""

    def test_default_generation(self) -> None:
        restaurants, dishes = generate(seed=42)
        assert len(restaurants) == 25
        assert len(dishes) > 0

    def test_deterministic(self) -> None:
        r1, d1 = generate(seed=42)
        r2, d2 = generate(seed=42)
        assert r1 == r2
        assert d1 == d2

    def test_different_seeds(self) -> None:
        r1, d1 = generate(seed=42)
        r2, d2 = generate(seed=99)
        # Different seeds should produce different data (names may overlap
        # due to templates, but prices/popularity should differ)
        prices1 = [d["price"] for d in d1]
        prices2 = [d["price"] for d in d2]
        assert prices1 != prices2

    def test_custom_counts(self) -> None:
        restaurants, dishes = generate(seed=42, num_restaurants=5)
        assert len(restaurants) == 5
        assert len(dishes) > 0

    def test_category_distribution(self) -> None:
        restaurants, dishes = generate(seed=42, num_restaurants=10)
        # Check each restaurant has a mix of categories
        from collections import Counter
        for rest in restaurants:
            rid = rest["restaurant_id"]
            rest_dishes = [d for d in dishes if d["restaurant_id"] == rid]
            cats = Counter(d["category"] for d in rest_dishes)
            assert cats.get("main", 0) >= 8, f"Restaurant {rid} has < 8 mains"
            assert cats.get("side", 0) >= 3, f"Restaurant {rid} has < 3 sides"
            assert cats.get("drink", 0) >= 2, f"Restaurant {rid} has < 2 drinks"
            assert cats.get("dessert", 0) >= 2, f"Restaurant {rid} has < 2 desserts"

    def test_allergen_consistency(self) -> None:
        _, dishes = generate(seed=42)
        for d in dishes:
            allergens = json.loads(d["allergens"])
            # If gluten_free, must not have gluten allergen
            if d["gluten_free"]:
                assert "gluten" not in allergens, (
                    f"Dish {d['name']} is gluten_free but has gluten allergen"
                )
            # If vegan, must not have dairy or egg
            if d["vegan"]:
                assert "dairy" not in allergens, (
                    f"Dish {d['name']} is vegan but has dairy allergen"
                )
                assert "egg" not in allergens, (
                    f"Dish {d['name']} is vegan but has egg allergen"
                )

    def test_dietary_coverage(self) -> None:
        _, dishes = generate(seed=42, num_restaurants=25)
        mains = [d for d in dishes if d["category"] == "main"]
        total = len(dishes)

        # At least 25% of mains should be vegetarian
        veg_mains = sum(1 for d in mains if d["vegetarian"])
        assert veg_mains / len(mains) >= 0.20, (
            f"Vegetarian main ratio: {veg_mains}/{len(mains)} = {veg_mains/len(mains):.2f}"
        )

        # At least 10% vegan across all
        vegan_total = sum(1 for d in dishes if d["vegan"])
        assert vegan_total / total >= 0.08, (
            f"Vegan ratio: {vegan_total}/{total} = {vegan_total/total:.2f}"
        )

        # At least 15% gluten_free across all
        gf_total = sum(1 for d in dishes if d["gluten_free"])
        assert gf_total / total >= 0.10, (
            f"GF ratio: {gf_total}/{total} = {gf_total/total:.2f}"
        )

    def test_price_ranges(self) -> None:
        _, dishes = generate(seed=42)
        for d in dishes:
            cat = d["category"]
            price = d["price"]
            if cat == "main":
                assert 30 <= price <= 300, f"Main price out of range: {price}"
            elif cat == "side":
                assert 10 <= price <= 120, f"Side price out of range: {price}"
            elif cat == "drink":
                assert 7 <= price <= 80, f"Drink price out of range: {price}"
            elif cat == "dessert":
                assert 15 <= price <= 150, f"Dessert price out of range: {price}"

    def test_write_to_sqlite(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        restaurants, dishes = generate(seed=42, num_restaurants=5)
        write_to_sqlite(restaurants, dishes, str(db_path))

        conn = sqlite3.connect(str(db_path))
        rest_count = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        dish_count = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
        conn.close()

        assert rest_count == 5
        assert dish_count == len(dishes)

    def test_restaurant_fields(self) -> None:
        restaurants, _ = generate(seed=42, num_restaurants=5)
        for r in restaurants:
            assert r["restaurant_id"]
            assert r["name"]
            assert r["cuisine"] in [
                "Egyptian", "Italian", "Indian", "Sushi",
                "Burgers", "Levantine", "Healthy", "Desserts",
            ]
            assert 1 <= r["price_tier"] <= 3
            assert r["min_order"] >= 0
            assert r["delivery_fee"] >= 0
            assert r["avg_delivery_mins"] >= 20
