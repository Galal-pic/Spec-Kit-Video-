"""Tests for the OR-Tools basket solver."""

from __future__ import annotations

import pytest

from basket_reco.schemas import (
    BasketSolution,
    CategoryPlan,
    DietType,
    Dish,
    DishCategory,
    GroupMealRequest,
    HardConstraints,
    InfeasibleResult,
    PersonConstraint,
    Restaurant,
    SoftPreferences,
)
from basket_reco.solver.basket_solver import solve_basket


class TestSolverFeasible:
    """Tests for feasible basket scenarios."""

    def test_basic_feasible(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Basic 2-person order should find a feasible solution."""
        request = GroupMealRequest(
            total_budget=500,
            prefer_single_restaurant=True,
            group_size=2,
            people=[
                PersonConstraint(label="Alice", diet=DietType.OMNIVORE),
                PersonConstraint(label="Bob", diet=DietType.OMNIVORE),
            ],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, BasketSolution)
        assert result.feasible
        assert result.total_cost <= 500
        assert len([d for d in result.selected_dishes if d.category == DishCategory.MAIN]) == 2
        assert len([d for d in result.selected_dishes if d.category == DishCategory.SIDE]) == 1
        assert len([d for d in result.selected_dishes if d.category == DishCategory.DRINK]) == 2

    def test_vegetarian_constraint(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Vegetarian person should get a vegetarian main."""
        request = GroupMealRequest(
            total_budget=500,
            prefer_single_restaurant=True,
            group_size=2,
            people=[
                PersonConstraint(label="Veg Person", diet=DietType.VEGETARIAN),
                PersonConstraint(label="Omni Person", diet=DietType.OMNIVORE),
            ],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, BasketSolution)
        assert result.feasible

        # Check person assignment
        veg_assignment = next(
            (a for a in result.person_assignments if a.person_label == "Veg Person"), None
        )
        assert veg_assignment is not None
        assert veg_assignment.dish.vegetarian

    def test_gluten_allergy_constraint(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Person with gluten allergy should get a gluten-free main."""
        request = GroupMealRequest(
            total_budget=500,
            prefer_single_restaurant=True,
            group_size=2,
            people=[
                PersonConstraint(label="GF Person", strict_gluten_allergy=True, avoid_allergens=["gluten"]),
                PersonConstraint(label="Normal Person", diet=DietType.OMNIVORE),
            ],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, BasketSolution)
        assert result.feasible

        gf_assignment = next(
            (a for a in result.person_assignments if a.person_label == "GF Person"), None
        )
        assert gf_assignment is not None
        assert gf_assignment.dish.gluten_free
        assert "gluten" not in gf_assignment.dish.allergens

    def test_mixed_constraints(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Mixed vegetarian + gluten allergy."""
        request = GroupMealRequest(
            total_budget=500,
            prefer_single_restaurant=True,
            group_size=3,
            people=[
                PersonConstraint(label="Veg", diet=DietType.VEGETARIAN),
                PersonConstraint(label="GF", strict_gluten_allergy=True, avoid_allergens=["gluten"]),
                PersonConstraint(label="Omni", diet=DietType.OMNIVORE),
            ],
            category_plan=CategoryPlan(mains=3, sides=1, drinks=3, desserts=0),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, BasketSolution)
        assert result.feasible

        # Verify assignments
        for assignment in result.person_assignments:
            if assignment.person_label == "Veg":
                assert assignment.dish.vegetarian
            if assignment.person_label == "GF":
                assert assignment.dish.gluten_free
                assert "gluten" not in assignment.dish.allergens

    def test_budget_constraint(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Total cost must not exceed budget."""
        request = GroupMealRequest(
            total_budget=300,
            prefer_single_restaurant=True,
            group_size=2,
            people=[
                PersonConstraint(label="P1", diet=DietType.OMNIVORE),
                PersonConstraint(label="P2", diet=DietType.OMNIVORE),
            ],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, BasketSolution)
        assert result.feasible
        assert result.total_cost <= 300

    def test_single_restaurant_constraint(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """All dishes should come from one restaurant."""
        request = GroupMealRequest(
            total_budget=500,
            prefer_single_restaurant=True,
            group_size=2,
            people=[
                PersonConstraint(label="P1"),
                PersonConstraint(label="P2"),
            ],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, BasketSolution)
        assert result.feasible
        rest_ids = {d.restaurant_id for d in result.selected_dishes}
        assert len(rest_ids) == 1

    def test_person_assignments_count(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Each person should get exactly one main assignment."""
        request = GroupMealRequest(
            total_budget=500,
            prefer_single_restaurant=True,
            group_size=3,
            people=[
                PersonConstraint(label="P1"),
                PersonConstraint(label="P2"),
                PersonConstraint(label="P3"),
            ],
            category_plan=CategoryPlan(mains=3, sides=1, drinks=3, desserts=0),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, BasketSolution)
        assert result.feasible
        assert len(result.person_assignments) == 3
        assigned_people = {a.person_index for a in result.person_assignments}
        assert assigned_people == {0, 1, 2}


class TestSolverInfeasible:
    """Tests for infeasible scenarios."""

    def test_budget_too_low(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Extremely low budget should be infeasible."""
        request = GroupMealRequest(
            total_budget=10,
            prefer_single_restaurant=True,
            group_size=4,
            people=[PersonConstraint(label=f"P{i+1}") for i in range(4)],
            category_plan=CategoryPlan(mains=4, sides=2, drinks=4, desserts=0),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, InfeasibleResult)
        assert not result.feasible
        assert len(result.reason_codes) > 0

    def test_no_candidates(
        self, handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Empty candidate list should be infeasible."""
        request = GroupMealRequest(
            total_budget=500,
            group_size=2,
            people=[PersonConstraint(label="P1"), PersonConstraint(label="P2")],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = solve_basket(request, [], handcrafted_restaurant_meta)
        assert isinstance(result, InfeasibleResult)
        assert not result.feasible
        assert "NO_CANDIDATES" in result.reason_codes

    def test_impossible_dietary_requirement(self) -> None:
        """All mains are non-vegetarian but 3 people are vegetarian."""
        non_veg_mains = [
            Dish(dish_id=f"m{i}", restaurant_id="r1", name=f"Meat Dish {i}",
                 category=DishCategory.MAIN, price=80,
                 vegetarian=False, vegan=False, gluten_free=True,
                 allergens=[], spicy_level=0, calories=500,
                 popularity=70, tags=[])
            for i in range(5)
        ]
        sides = [
            Dish(dish_id="s1", restaurant_id="r1", name="Salad",
                 category=DishCategory.SIDE, price=30,
                 vegetarian=True, vegan=True, gluten_free=True,
                 allergens=[], spicy_level=0, calories=100,
                 popularity=60, tags=[]),
        ]
        drinks = [
            Dish(dish_id=f"d{i}", restaurant_id="r1", name=f"Drink {i}",
                 category=DishCategory.DRINK, price=20,
                 vegetarian=True, vegan=True, gluten_free=True,
                 allergens=[], spicy_level=0, calories=50,
                 popularity=50, tags=[])
            for i in range(3)
        ]
        meta = {
            "r1": Restaurant(restaurant_id="r1", name="Test", cuisine="Test",
                             price_tier=1, min_order=0, delivery_fee=0,
                             avg_delivery_mins=30, open_now=True),
        }

        request = GroupMealRequest(
            total_budget=1000,
            prefer_single_restaurant=True,
            group_size=3,
            people=[
                PersonConstraint(label="V1", diet=DietType.VEGETARIAN),
                PersonConstraint(label="V2", diet=DietType.VEGETARIAN),
                PersonConstraint(label="V3", diet=DietType.VEGETARIAN),
            ],
            category_plan=CategoryPlan(mains=3, sides=1, drinks=3, desserts=0),
        )
        result = solve_basket(request, non_veg_mains + sides + drinks, meta)
        assert isinstance(result, InfeasibleResult)
        assert not result.feasible

    def test_infeasible_has_relaxations(
        self, handcrafted_dishes: list[Dish], handcrafted_restaurant_meta: dict[str, Restaurant]
    ) -> None:
        """Infeasible result should include relaxation suggestions."""
        request = GroupMealRequest(
            total_budget=10,
            prefer_single_restaurant=True,
            group_size=4,
            people=[PersonConstraint(label=f"P{i+1}") for i in range(4)],
            category_plan=CategoryPlan(mains=4, sides=2, drinks=4, desserts=2),
        )
        result = solve_basket(request, handcrafted_dishes, handcrafted_restaurant_meta)
        assert isinstance(result, InfeasibleResult)
        assert len(result.suggested_relaxations) > 0


class TestSolverSharedItemSafety:
    """Tests for shared item allergen safety."""

    def test_shared_items_safe_for_all(self) -> None:
        """Shared sides/drinks must be safe for all people's allergens."""
        dishes = [
            # Mains
            Dish(dish_id="m1", restaurant_id="r1", name="Chicken",
                 category=DishCategory.MAIN, price=80,
                 vegetarian=False, vegan=False, gluten_free=True,
                 allergens=[], spicy_level=0, calories=500,
                 popularity=80, tags=[]),
            Dish(dish_id="m2", restaurant_id="r1", name="Veggie Bowl",
                 category=DishCategory.MAIN, price=70,
                 vegetarian=True, vegan=True, gluten_free=True,
                 allergens=[], spicy_level=0, calories=350,
                 popularity=75, tags=[]),
            # Side WITH nuts
            Dish(dish_id="s1", restaurant_id="r1", name="Nutty Salad",
                 category=DishCategory.SIDE, price=35,
                 vegetarian=True, vegan=True, gluten_free=True,
                 allergens=["nuts"], spicy_level=0, calories=200,
                 popularity=70, tags=[]),
            # Side WITHOUT nuts
            Dish(dish_id="s2", restaurant_id="r1", name="Plain Salad",
                 category=DishCategory.SIDE, price=30,
                 vegetarian=True, vegan=True, gluten_free=True,
                 allergens=[], spicy_level=0, calories=100,
                 popularity=60, tags=[]),
            # Drinks
            Dish(dish_id="d1", restaurant_id="r1", name="Water",
                 category=DishCategory.DRINK, price=15,
                 vegetarian=True, vegan=True, gluten_free=True,
                 allergens=[], spicy_level=0, calories=0,
                 popularity=50, tags=[]),
            Dish(dish_id="d2", restaurant_id="r1", name="Juice",
                 category=DishCategory.DRINK, price=25,
                 vegetarian=True, vegan=True, gluten_free=True,
                 allergens=[], spicy_level=0, calories=100,
                 popularity=65, tags=[]),
        ]
        meta = {
            "r1": Restaurant(restaurant_id="r1", name="Test", cuisine="Test",
                             price_tier=1, min_order=0, delivery_fee=0,
                             avg_delivery_mins=30, open_now=True),
        }

        # Person 2 avoids nuts
        request = GroupMealRequest(
            total_budget=500,
            prefer_single_restaurant=True,
            group_size=2,
            people=[
                PersonConstraint(label="Normal", diet=DietType.OMNIVORE),
                PersonConstraint(label="No Nuts", avoid_allergens=["nuts"]),
            ],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = solve_basket(request, dishes, meta)
        assert isinstance(result, BasketSolution)
        assert result.feasible

        # The selected side must be "Plain Salad" (no nuts)
        sides = [d for d in result.selected_dishes if d.category == DishCategory.SIDE]
        for side in sides:
            assert "nuts" not in side.allergens, f"Selected side {side.name} has nuts!"
