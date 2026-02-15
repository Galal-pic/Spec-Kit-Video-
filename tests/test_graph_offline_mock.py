"""Tests for the LangGraph workflow with mocked OpenAI calls."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from basket_reco.graph.build_graph import (
    compile_graph,
    explain_node,
    parse_request_node,
    retrieve_candidates_node,
    solve_basket_node,
    run_graph_offline,
)
from basket_reco.graph.state import GraphState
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


def _mock_request() -> GroupMealRequest:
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


class TestParseRequestNode:
    """Tests for the parse_request_node with mocked OpenAI."""

    @patch("basket_reco.llm.openai_client.parse_request")
    def test_parse_success(self, mock_parse: MagicMock) -> None:
        mock_parse.return_value = _mock_request()
        state: GraphState = {
            "user_text": "4 people, 2 vegetarian, budget 400",
            "debug": {},
        }
        result = parse_request_node(state)
        assert result["request"] is not None
        assert result["request"].group_size == 4

    @patch("basket_reco.llm.openai_client.parse_request")
    def test_parse_failure(self, mock_parse: MagicMock) -> None:
        mock_parse.side_effect = ValueError("LLM error")
        state: GraphState = {
            "user_text": "invalid",
            "debug": {},
        }
        result = parse_request_node(state)
        assert result["request"] is None
        assert "error" in result


class TestRetrieveCandidatesNode:
    """Tests for retrieve_candidates_node."""

    def test_retrieve_with_db(self, temp_db: str) -> None:
        request = _mock_request()
        state: GraphState = {
            "request": request,
            "debug": {"db_path": temp_db},
        }
        result = retrieve_candidates_node(state)
        assert len(result["candidates"]) > 0

    def test_retrieve_no_request(self, temp_db: str) -> None:
        state: GraphState = {
            "request": None,
            "debug": {"db_path": temp_db},
        }
        result = retrieve_candidates_node(state)
        assert result["candidates"] == []


class TestSolveBasketNode:
    """Tests for solve_basket_node."""

    def test_solve_with_candidates(self, temp_db: str) -> None:
        request = _mock_request()
        # First retrieve candidates
        state: GraphState = {
            "request": request,
            "debug": {"db_path": temp_db},
        }
        retrieve_result = retrieve_candidates_node(state)
        candidates = retrieve_result["candidates"]

        state_for_solve: GraphState = {
            "request": request,
            "candidates": candidates,
            "debug": {"db_path": temp_db},
        }
        result = solve_basket_node(state_for_solve)
        assert result["solution"] is not None
        # Could be feasible or infeasible depending on data


class TestExplainNode:
    """Tests for explain_node with mocked OpenAI."""

    @patch("basket_reco.llm.openai_client.generate_explanation")
    def test_explain_feasible(self, mock_explain: MagicMock) -> None:
        mock_explain.return_value = "Here's your meal recommendation!"

        solution = BasketSolution(
            feasible=True,
            selected_dishes=[],
            person_assignments=[],
            total_food_cost=300,
            delivery_fee=20,
            total_cost=320,
            restaurant_names=["Test Restaurant"],
            constraint_checklist={"budget_ok": True},
        )
        state: GraphState = {
            "solution": solution,
            "request": _mock_request(),
            "debug": {},
        }
        result = explain_node(state)
        assert "response_text" in result
        assert len(result["response_text"]) > 0

    def test_explain_fallback_on_error(self) -> None:
        """When OpenAI fails, fallback explanation should work."""
        solution = BasketSolution(
            feasible=True,
            selected_dishes=[],
            person_assignments=[],
            total_food_cost=300,
            delivery_fee=20,
            total_cost=320,
            restaurant_names=["Test Restaurant"],
            constraint_checklist={"budget_ok": True},
        )
        state: GraphState = {
            "solution": solution,
            "request": _mock_request(),
            "debug": {},
        }
        # This will fail on import/call since no OPENAI_API_KEY, but fallback kicks in
        with patch("basket_reco.llm.openai_client.generate_explanation",
                    side_effect=Exception("No API key")):
            result = explain_node(state)
        assert "response_text" in result
        assert len(result["response_text"]) > 0


class TestFullGraphOffline:
    """End-to-end graph test with all LLM calls mocked."""

    @patch("basket_reco.llm.openai_client.generate_explanation")
    @patch("basket_reco.llm.openai_client.parse_request")
    def test_full_graph(
        self, mock_parse: MagicMock, mock_explain: MagicMock, temp_db: str
    ) -> None:
        mock_parse.return_value = _mock_request()
        mock_explain.return_value = "Your meal is ready! Budget OK, all constraints met."

        graph = compile_graph()
        initial_state: GraphState = {
            "user_text": "4 people, 2 vegetarian, 1 gluten allergy, budget 400",
            "request": None,
            "candidates": [],
            "solution": None,
            "response_text": "",
            "debug": {"db_path": temp_db},
            "error": None,
        }
        final_state = graph.invoke(initial_state)

        assert final_state["response_text"]
        assert final_state["solution"] is not None

    def test_run_graph_offline_function(self, temp_db: str) -> None:
        """Test the run_graph_offline helper."""
        request = _mock_request()
        result = run_graph_offline(request, db_path=temp_db)
        assert "response_text" in result
        assert result["solution"] is not None
