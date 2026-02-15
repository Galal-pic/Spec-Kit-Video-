"""Integration tests that call real OpenAI API.

These tests are skipped unless OPENAI_API_KEY is set in the environment.
"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.integration

OPENAI_KEY = os.getenv("OPENAI_API_KEY", "")
skip_no_key = pytest.mark.skipif(
    not OPENAI_KEY,
    reason="OPENAI_API_KEY not set – skipping integration test",
)


@skip_no_key
class TestOpenAIPlannerIntegration:
    """Test real OpenAI planner call."""

    def test_parse_simple_request(self) -> None:
        from basket_reco.llm.openai_client import parse_request

        result = parse_request(
            "I need food for 3 people: 1 vegetarian, budget 300 EGP, prefer one restaurant"
        )
        assert result.group_size == 3
        assert result.total_budget == 300
        assert len(result.people) == 3
        # At least one person should be vegetarian
        veg_count = sum(1 for p in result.people if p.diet.value == "vegetarian")
        assert veg_count >= 1


@skip_no_key
class TestOpenAIExplainerIntegration:
    """Test real OpenAI explainer call."""

    def test_generate_explanation(self) -> None:
        from basket_reco.llm.openai_client import generate_explanation

        response = generate_explanation(
            system_prompt="You are a helpful food assistant.",
            user_prompt="Say 'test passed' in one sentence.",
        )
        assert len(response) > 0


@skip_no_key
class TestFullGraphIntegration:
    """Full graph with real OpenAI calls."""

    def test_full_run(self, temp_db: str) -> None:
        from basket_reco.graph.build_graph import run_graph

        result = run_graph(
            "I need food for 2 people, budget 300 EGP, one restaurant",
            db_path=temp_db,
        )
        assert result["response_text"]
        assert result["solution"] is not None


@pytest.fixture
def temp_db(tmp_path) -> str:
    from basket_reco.data.generate_synth_data import generate, write_to_sqlite

    db_path = str(tmp_path / "integration_menu.db")
    restaurants, dishes = generate(seed=42, num_restaurants=10)
    write_to_sqlite(restaurants, dishes, db_path)
    return db_path
