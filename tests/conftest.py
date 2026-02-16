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


# =============================================================================
# Retrieval-specific test fixtures for deterministic ranking verification
# =============================================================================


@pytest.fixture
def retrieval_test_db(tmp_path: Path) -> str:
    """
    Create a deterministic test DB with 3+ restaurants having known
    cuisine/diet/allergen distributions for ranking verification.

    Restaurant characteristics:
    - r1_italian_veg_rich: High vegetarian mains (6/10), Italian, open, min_order=50
    - r2_mexican_spicy: Low vegetarian mains (2/10), Mexican, open, min_order=80
    - r3_asian_closed: Medium vegetarian mains (4/10), Asian, CLOSED, min_order=60
    - r4_middle_east_gluten: Medium vegetarian mains (4/10), Middle Eastern, open, min_order=100
    """
    db_path = str(tmp_path / "retrieval_test.db")

    # Define restaurants with known characteristics
    restaurants = [
        Restaurant(
            restaurant_id="r1_italian_veg_rich",
            name="Italian Veggie Paradise",
            cuisine="Italian",
            price_tier=2,
            min_order=50,
            delivery_fee=15,
            avg_delivery_mins=30,
            open_now=True,
        ),
        Restaurant(
            restaurant_id="r2_mexican_spicy",
            name="Spicy Mexican Grill",
            cuisine="Mexican",
            price_tier=1,
            min_order=80,
            delivery_fee=10,
            avg_delivery_mins=25,
            open_now=True,
        ),
        Restaurant(
            restaurant_id="r3_asian_closed",
            name="Asian Fusion (Closed)",
            cuisine="Asian",
            price_tier=2,
            min_order=60,
            delivery_fee=12,
            avg_delivery_mins=35,
            open_now=False,  # CLOSED - for testing open_now filtering
        ),
        Restaurant(
            restaurant_id="r4_middle_east_gluten",
            name="Middle Eastern Kitchen",
            cuisine="Middle Eastern",
            price_tier=3,
            min_order=100,
            delivery_fee=20,
            avg_delivery_mins=40,
            open_now=True,
        ),
    ]

    # Define dishes with known characteristics
    dishes = []

    # r1: Italian - High vegetarian mains (6/10), no gluten allergens, low spice
    for i in range(6):
        dishes.append(Dish(
            dish_id=f"r1_veg_main_{i}",
            restaurant_id="r1_italian_veg_rich",
            restaurant_name="Italian Veggie Paradise",
            name=f"Vegetarian Pasta {i}",
            category=DishCategory.MAIN,
            price=70 + i * 5,
            vegetarian=True,
            vegan=i % 2 == 0,
            gluten_free=True,
            allergens=[],
            spicy_level=0,
            calories=400 + i * 20,
            popularity=80 - i * 2,
            tags=["comfort", "italian"],
        ))
    # r1: Non-vegetarian mains (4/10)
    for i in range(4):
        dishes.append(Dish(
            dish_id=f"r1_meat_main_{i}",
            restaurant_id="r1_italian_veg_rich",
            restaurant_name="Italian Veggie Paradise",
            name=f"Meat Dish {i}",
            category=DishCategory.MAIN,
            price=80 + i * 5,
            vegetarian=False,
            vegan=False,
            gluten_free=i % 2 == 0,
            allergens=["gluten"] if i % 2 == 0 else [],
            spicy_level=0,
            calories=500 + i * 20,
            popularity=75 - i * 2,
            tags=["comfort", "italian"],
        ))

    # r2: Mexican - Low vegetarian mains (2/10), high spice, gluten allergens
    for i in range(2):
        dishes.append(Dish(
            dish_id=f"r2_veg_main_{i}",
            restaurant_id="r2_mexican_spicy",
            restaurant_name="Spicy Mexican Grill",
            name=f"Veggie Taco {i}",
            category=DishCategory.MAIN,
            price=60 + i * 5,
            vegetarian=True,
            vegan=True,
            gluten_free=True,
            allergens=[],
            spicy_level=2,
            calories=350 + i * 20,
            popularity=70 - i,
            tags=["spicy", "mexican"],
        ))
    # r2: Non-vegetarian mains (8/10), high spice, gluten allergens
    for i in range(8):
        dishes.append(Dish(
            dish_id=f"r2_meat_main_{i}",
            restaurant_id="r2_mexican_spicy",
            restaurant_name="Spicy Mexican Grill",
            name=f"Spicy Meat Dish {i}",
            category=DishCategory.MAIN,
            price=70 + i * 5,
            vegetarian=False,
            vegan=False,
            gluten_free=i % 2 == 0,
            allergens=["gluten"] if i % 2 == 0 else [],
            spicy_level=2 + (i % 2),
            calories=450 + i * 20,
            popularity=80 - i,
            tags=["spicy", "mexican"],
        ))

    # r3: Asian - Medium vegetarian mains (4/10), mixed spice, CLOSED restaurant
    for i in range(4):
        dishes.append(Dish(
            dish_id=f"r3_veg_main_{i}",
            restaurant_id="r3_asian_closed",
            restaurant_name="Asian Fusion (Closed)",
            name=f"Veggie Stir Fry {i}",
            category=DishCategory.MAIN,
            price=65 + i * 5,
            vegetarian=True,
            vegan=i % 2 == 0,
            gluten_free=False,
            allergens=["soy"] if i % 2 == 0 else [],
            spicy_level=1,
            calories=380 + i * 20,
            popularity=75 - i,
            tags=["asian", "light"],
        ))
    for i in range(6):
        dishes.append(Dish(
            dish_id=f"r3_meat_main_{i}",
            restaurant_id="r3_asian_closed",
            restaurant_name="Asian Fusion (Closed)",
            name=f"Meat Dish {i}",
            category=DishCategory.MAIN,
            price=75 + i * 5,
            vegetarian=False,
            vegan=False,
            gluten_free=False,
            allergens=["gluten"] if i % 2 == 0 else [],
            spicy_level=1 + (i % 2),
            calories=480 + i * 20,
            popularity=78 - i,
            tags=["asian"],
        ))

    # r4: Middle Eastern - Medium vegetarian mains (4/10), gluten allergens
    for i in range(4):
        dishes.append(Dish(
            dish_id=f"r4_veg_main_{i}",
            restaurant_id="r4_middle_east_gluten",
            restaurant_name="Middle Eastern Kitchen",
            name=f"Veggie Dish {i}",
            category=DishCategory.MAIN,
            price=85 + i * 5,
            vegetarian=True,
            vegan=i % 2 == 0,
            gluten_free=False,
            allergens=["gluten"],
            spicy_level=0,
            calories=420 + i * 20,
            popularity=72 - i,
            tags=["middle_eastern"],
        ))
    for i in range(6):
        dishes.append(Dish(
            dish_id=f"r4_meat_main_{i}",
            restaurant_id="r4_middle_east_gluten",
            restaurant_name="Middle Eastern Kitchen",
            name=f"Meat Dish {i}",
            category=DishCategory.MAIN,
            price=95 + i * 5,
            vegetarian=False,
            vegan=False,
            gluten_free=False,
            allergens=["gluten", "dairy"],
            spicy_level=1,
            calories=520 + i * 20,
            popularity=76 - i,
            tags=["middle_eastern"],
        ))

    # Add some sides, drinks, and desserts for allergen testing
    # Shared items (sides/drinks) must be safe for ALL group members
    dishes.extend([
        Dish(
            dish_id="shared_side_safe",
            restaurant_id="r1_italian_veg_rich",
            restaurant_name="Italian Veggie Paradise",
            name="Garden Salad",
            category=DishCategory.SIDE,
            price=30,
            vegetarian=True,
            vegan=True,
            gluten_free=True,
            allergens=[],
            spicy_level=0,
            calories=100,
            popularity=60,
            tags=["light"],
        ),
        Dish(
            dish_id="shared_side_gluten",
            restaurant_id="r2_mexican_spicy",
            restaurant_name="Spicy Mexican Grill",
            name="Garlic Bread",
            category=DishCategory.SIDE,
            price=25,
            vegetarian=True,
            vegan=False,
            gluten_free=False,
            allergens=["gluten", "dairy"],
            spicy_level=0,
            calories=200,
            popularity=70,
            tags=["comfort"],
        ),
        Dish(
            dish_id="shared_drink_safe",
            restaurant_id="r1_italian_veg_rich",
            restaurant_name="Italian Veggie Paradise",
            name="Fresh Juice",
            category=DishCategory.DRINK,
            price=20,
            vegetarian=True,
            vegan=True,
            gluten_free=True,
            allergens=[],
            spicy_level=0,
            calories=80,
            popularity=65,
            tags=["fresh"],
        ),
    ])

    # Convert Pydantic models to dictionaries for write_to_sqlite
    restaurants_dicts = [r.model_dump() for r in restaurants]
    dishes_dicts = []
    for d in dishes:
        dish_dict = d.model_dump(mode='json')
        # Convert allergens and tags lists to JSON strings for SQLite
        dish_dict['allergens'] = json.dumps(dish_dict['allergens'])
        dish_dict['tags'] = json.dumps(dish_dict['tags'])
        dishes_dicts.append(dish_dict)
    
    write_to_sqlite(restaurants_dicts, dishes_dicts, db_path)
    return db_path


@pytest.fixture
def retrieval_test_restaurants() -> list[Restaurant]:
    """
    Return the restaurant metadata for the retrieval test DB.
    Useful for testing ranking without DB access.
    """
    return [
        Restaurant(
            restaurant_id="r1_italian_veg_rich",
            name="Italian Veggie Paradise",
            cuisine="Italian",
            price_tier=2,
            min_order=50,
            delivery_fee=15,
            avg_delivery_mins=30,
            open_now=True,
        ),
        Restaurant(
            restaurant_id="r2_mexican_spicy",
            name="Spicy Mexican Grill",
            cuisine="Mexican",
            price_tier=1,
            min_order=80,
            delivery_fee=10,
            avg_delivery_mins=25,
            open_now=True,
        ),
        Restaurant(
            restaurant_id="r3_asian_closed",
            name="Asian Fusion (Closed)",
            cuisine="Asian",
            price_tier=2,
            min_order=60,
            delivery_fee=12,
            avg_delivery_mins=35,
            open_now=False,
        ),
        Restaurant(
            restaurant_id="r4_middle_east_gluten",
            name="Middle Eastern Kitchen",
            cuisine="Middle Eastern",
            price_tier=3,
            min_order=100,
            delivery_fee=20,
            avg_delivery_mins=40,
            open_now=True,
        ),
    ]


@pytest.fixture
def retrieval_test_request_vegan_group() -> GroupMealRequest:
    """
    Request with 3 vegans and budget 500 EGP.
    Used to verify candidate set contains enough vegan mains.
    """
    return GroupMealRequest(
        raw_user_text="3 vegans, budget 500 EGP",
        total_budget=500,
        prefer_single_restaurant=False,
        group_size=3,
        people=[
            PersonConstraint(label="Vegan 1", diet=DietType.VEGAN),
            PersonConstraint(label="Vegan 2", diet=DietType.VEGAN),
            PersonConstraint(label="Vegan 3", diet=DietType.VEGAN),
        ],
        category_plan=CategoryPlan(mains=3, sides=2, drinks=3, desserts=0),
        hard_constraints=HardConstraints(),
        soft_preferences=SoftPreferences(),
    )


@pytest.fixture
def retrieval_test_request_spicy_preference() -> GroupMealRequest:
    """
    Request with spicy preference set to level 2.
    Used to verify spicy matching bonus.
    """
    return GroupMealRequest(
        raw_user_text="Spicy food please, budget 400 EGP",
        total_budget=400,
        prefer_single_restaurant=False,
        group_size=2,
        people=[
            PersonConstraint(label="Person 1"),
            PersonConstraint(label="Person 2"),
        ],
        category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        hard_constraints=HardConstraints(),
        soft_preferences=SoftPreferences(
            spicy_preference=2,
            style_tags=["spicy", "mexican"],
        ),
    )


@pytest.fixture
def retrieval_test_request_gluten_allergy() -> GroupMealRequest:
    """
    Request with gluten allergy.
    Used to verify allergen pre-filtering.
    """
    return GroupMealRequest(
        raw_user_text="Gluten allergy, budget 400 EGP",
        total_budget=400,
        prefer_single_restaurant=False,
        group_size=2,
        people=[
            PersonConstraint(
                label="Person 1",
                strict_gluten_allergy=True,
                avoid_allergens=["gluten"],
            ),
            PersonConstraint(label="Person 2"),
        ],
        category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        hard_constraints=HardConstraints(),
        soft_preferences=SoftPreferences(),
    )
