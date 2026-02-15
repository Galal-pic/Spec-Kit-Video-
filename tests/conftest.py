"""Shared test fixtures."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

from basket_reco.data.generate_synth_data import generate, write_to_sqlite
from basket_reco.schemas import (
    CategoryPlan,
    DietType,
    Dish,
    DishCategory,
    GroupMealRequest,
    HardConstraints,
    PersonConstraint,
    Restaurant,
    SoftPreferences,
)


@pytest.fixture
def temp_db(tmp_path: Path) -> str:
    """Create a temporary SQLite DB with synthetic data."""
    db_path = str(tmp_path / "test_menu.db")
    restaurants, dishes = generate(seed=42, num_restaurants=10, dishes_per_restaurant=18)
    write_to_sqlite(restaurants, dishes, db_path)
    return db_path


@pytest.fixture
def sample_request() -> GroupMealRequest:
    """A standard 4-person request with dietary constraints."""
    return GroupMealRequest(
        raw_user_text="4 people, 2 vegetarian, 1 gluten allergy, budget 400 EGP",
        total_budget=400,
        prefer_single_restaurant=True,
        group_size=4,
        people=[
            PersonConstraint(label="Person 1", diet=DietType.VEGETARIAN),
            PersonConstraint(label="Person 2", diet=DietType.VEGETARIAN),
            PersonConstraint(label="Person 3", strict_gluten_allergy=True, avoid_allergens=["gluten"]),
            PersonConstraint(label="Person 4", diet=DietType.OMNIVORE),
        ],
        category_plan=CategoryPlan(mains=4, sides=2, drinks=4, desserts=0),
        hard_constraints=HardConstraints(require_allergen_known=True),
        soft_preferences=SoftPreferences(),
    )


@pytest.fixture
def sample_request_relaxed_budget() -> GroupMealRequest:
    """Same as sample but with a higher budget and no single-restaurant constraint."""
    return GroupMealRequest(
        raw_user_text="4 people, 2 vegetarian, 1 gluten allergy, budget 800 EGP, any restaurant",
        total_budget=800,
        prefer_single_restaurant=False,
        group_size=4,
        people=[
            PersonConstraint(label="Person 1", diet=DietType.VEGETARIAN),
            PersonConstraint(label="Person 2", diet=DietType.VEGETARIAN),
            PersonConstraint(label="Person 3", strict_gluten_allergy=True, avoid_allergens=["gluten"]),
            PersonConstraint(label="Person 4", diet=DietType.OMNIVORE),
        ],
        category_plan=CategoryPlan(mains=4, sides=2, drinks=4, desserts=0),
        hard_constraints=HardConstraints(require_allergen_known=True),
        soft_preferences=SoftPreferences(),
    )


@pytest.fixture
def handcrafted_dishes() -> list[Dish]:
    """A small handcrafted set of dishes for solver testing."""
    return [
        # Mains
        Dish(dish_id="m1", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Grilled Chicken", category=DishCategory.MAIN, price=80,
             vegetarian=False, vegan=False, gluten_free=True, allergens=[],
             spicy_level=0, calories=500, popularity=80, tags=["grilled"]),
        Dish(dish_id="m2", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Veggie Stir Fry", category=DishCategory.MAIN, price=70,
             vegetarian=True, vegan=True, gluten_free=True, allergens=[],
             spicy_level=1, calories=350, popularity=75, tags=["light"]),
        Dish(dish_id="m3", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Pasta Bolognese", category=DishCategory.MAIN, price=90,
             vegetarian=False, vegan=False, gluten_free=False, allergens=["gluten"],
             spicy_level=0, calories=600, popularity=85, tags=["comfort"]),
        Dish(dish_id="m4", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Mushroom Risotto", category=DishCategory.MAIN, price=85,
             vegetarian=True, vegan=False, gluten_free=True, allergens=["dairy"],
             spicy_level=0, calories=450, popularity=70, tags=["comfort"]),
        Dish(dish_id="m5", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Grilled Salmon", category=DishCategory.MAIN, price=120,
             vegetarian=False, vegan=False, gluten_free=True, allergens=["seafood"],
             spicy_level=0, calories=400, popularity=90, tags=["high_protein"]),
        # Sides
        Dish(dish_id="s1", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Garden Salad", category=DishCategory.SIDE, price=35,
             vegetarian=True, vegan=True, gluten_free=True, allergens=[],
             spicy_level=0, calories=100, popularity=60, tags=["light"]),
        Dish(dish_id="s2", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Fries", category=DishCategory.SIDE, price=30,
             vegetarian=True, vegan=True, gluten_free=True, allergens=[],
             spicy_level=0, calories=350, popularity=80, tags=["fried"]),
        # Drinks
        Dish(dish_id="d1", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Water", category=DishCategory.DRINK, price=15,
             vegetarian=True, vegan=True, gluten_free=True, allergens=[],
             spicy_level=0, calories=0, popularity=50, tags=["light"]),
        Dish(dish_id="d2", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Orange Juice", category=DishCategory.DRINK, price=25,
             vegetarian=True, vegan=True, gluten_free=True, allergens=[],
             spicy_level=0, calories=110, popularity=70, tags=["fresh"]),
        Dish(dish_id="d3", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Lemonade", category=DishCategory.DRINK, price=20,
             vegetarian=True, vegan=True, gluten_free=True, allergens=[],
             spicy_level=0, calories=80, popularity=65, tags=["fresh"]),
        Dish(dish_id="d4", restaurant_id="r1", restaurant_name="Test Restaurant",
             name="Mint Tea", category=DishCategory.DRINK, price=18,
             vegetarian=True, vegan=True, gluten_free=True, allergens=[],
             spicy_level=0, calories=5, popularity=55, tags=["hot"]),
    ]


@pytest.fixture
def handcrafted_restaurant_meta() -> dict[str, Restaurant]:
    return {
        "r1": Restaurant(
            restaurant_id="r1",
            name="Test Restaurant",
            cuisine="Italian",
            price_tier=2,
            min_order=50,
            delivery_fee=15,
            avg_delivery_mins=30,
            open_now=True,
        ),
    }
