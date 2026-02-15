"""End-to-end offline tests using synthetic DB and no OpenAI calls."""

from __future__ import annotations

import pytest

from basket_reco.data.generate_synth_data import generate, write_to_sqlite
from basket_reco.graph.build_graph import run_graph_offline
from basket_reco.schemas import (
    BasketSolution,
    CategoryPlan,
    DietType,
    GroupMealRequest,
    HardConstraints,
    InfeasibleResult,
    PersonConstraint,
    SoftPreferences,
)


@pytest.fixture
def seeded_db(tmp_path) -> str:
    db_path = str(tmp_path / "e2e_menu.db")
    restaurants, dishes = generate(seed=42, num_restaurants=25)
    write_to_sqlite(restaurants, dishes, db_path)
    return db_path


class TestE2EHappyPath:
    """Happy path end-to-end tests."""

    def test_standard_group_order(self, seeded_db: str) -> None:
        """Standard 4-person order with mixed dietary needs."""
        request = GroupMealRequest(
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
        result = run_graph_offline(request, db_path=seeded_db)

        assert result["response_text"]
        solution = result["solution"]

        if isinstance(solution, BasketSolution) and solution.feasible:
            # Verify constraints
            assert solution.total_cost <= 400
            assert solution.constraint_checklist.get("budget_ok", False)

            # Verify vegetarian assignments
            for a in solution.person_assignments:
                if a.person_label in ("Person 1", "Person 2"):
                    assert a.dish.vegetarian, f"{a.person_label} got non-vegetarian: {a.dish.name}"
                if a.person_label == "Person 3":
                    assert a.dish.gluten_free, f"Person 3 got non-GF: {a.dish.name}"
                    assert "gluten" not in a.dish.allergens

            # Verify category counts
            mains = [d for d in solution.selected_dishes if d.category.value == "main"]
            assert len(mains) == 4
        else:
            # If infeasible, that's ok for tight budget - check it explains why
            assert isinstance(solution, InfeasibleResult)
            assert len(solution.reason_codes) > 0

    def test_simple_solo_order(self, seeded_db: str) -> None:
        """Single person, simple order."""
        request = GroupMealRequest(
            raw_user_text="Just me, budget 200 EGP",
            total_budget=200,
            prefer_single_restaurant=True,
            group_size=1,
            people=[PersonConstraint(label="Me", diet=DietType.OMNIVORE)],
            category_plan=CategoryPlan(mains=1, sides=1, drinks=1, desserts=0),
        )
        result = run_graph_offline(request, db_path=seeded_db)
        assert result["response_text"]
        solution = result["solution"]
        assert isinstance(solution, BasketSolution)
        assert solution.feasible
        assert solution.total_cost <= 200

    def test_relaxed_budget_multi_restaurant(self, seeded_db: str) -> None:
        """Higher budget, multiple restaurants allowed."""
        request = GroupMealRequest(
            raw_user_text="4 people, budget 800 EGP, any restaurant",
            total_budget=800,
            prefer_single_restaurant=False,
            group_size=4,
            people=[PersonConstraint(label=f"P{i+1}") for i in range(4)],
            category_plan=CategoryPlan(mains=4, sides=2, drinks=4, desserts=2),
        )
        result = run_graph_offline(request, db_path=seeded_db)
        solution = result["solution"]
        assert isinstance(solution, BasketSolution)
        assert solution.feasible
        assert solution.total_cost <= 800


class TestE2EInfeasible:
    """Tests for infeasible scenarios."""

    def test_impossible_budget(self, seeded_db: str) -> None:
        """Budget of 10 EGP for 4 people should be infeasible."""
        request = GroupMealRequest(
            total_budget=10,
            prefer_single_restaurant=True,
            group_size=4,
            people=[PersonConstraint(label=f"P{i+1}") for i in range(4)],
            category_plan=CategoryPlan(mains=4, sides=2, drinks=4, desserts=0),
        )
        result = run_graph_offline(request, db_path=seeded_db)
        solution = result["solution"]
        assert isinstance(solution, InfeasibleResult)
        assert not solution.feasible
        assert "response_text" in result
        assert len(result["response_text"]) > 0


class TestE2EResponseContent:
    """Tests that response content includes expected information."""

    def test_response_includes_budget_info(self, seeded_db: str) -> None:
        request = GroupMealRequest(
            raw_user_text="2 people, budget 300 EGP",
            total_budget=300,
            prefer_single_restaurant=True,
            group_size=2,
            people=[
                PersonConstraint(label="P1"),
                PersonConstraint(label="P2"),
            ],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = run_graph_offline(request, db_path=seeded_db)
        response = result["response_text"]
        # Response should mention cost/price info
        assert "EGP" in response or "cost" in response.lower() or "total" in response.lower()

    def test_response_includes_checklist(self, seeded_db: str) -> None:
        request = GroupMealRequest(
            total_budget=300,
            prefer_single_restaurant=True,
            group_size=2,
            people=[
                PersonConstraint(label="P1", diet=DietType.VEGETARIAN),
                PersonConstraint(label="P2"),
            ],
            category_plan=CategoryPlan(mains=2, sides=1, drinks=2, desserts=0),
        )
        result = run_graph_offline(request, db_path=seeded_db)
        response = result["response_text"]
        solution = result["solution"]
        if isinstance(solution, BasketSolution) and solution.feasible:
            assert "Checklist" in response or "checklist" in response.lower() or "OK" in response
