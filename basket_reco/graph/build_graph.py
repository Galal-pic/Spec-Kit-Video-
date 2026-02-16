"""Build and compile the LangGraph workflow for basket recommendation."""

from __future__ import annotations

import sqlite3
from typing import Any

from basket_reco.config import settings
from langgraph.graph import END, START, StateGraph

from basket_reco.db.menu_store import MenuStore
from basket_reco.graph.state import GraphState
from basket_reco.schemas import (
    BasketSolution,
    GroupMealRequest,
    InfeasibleResult,
)
from basket_reco.solver.basket_solver import solve_basket
from basket_reco.utils.logging import get_logger
from basket_reco.utils.validation import validate_request

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Node functions  (each takes state, returns partial state update)
# ---------------------------------------------------------------------------

def parse_request_node(state: GraphState) -> dict[str, Any]:
    """Node 1: Parse user text into GroupMealRequest via LLM."""
    from basket_reco.llm.openai_client import parse_request

    user_text = state["user_text"]
    debug: dict[str, Any] = state.get("debug", {})

    try:
        request = parse_request(user_text)
    except Exception as e:
        log.error("Planner failed: %s", e)
        return {
            "request": None,
            "error": f"Failed to parse request: {e}",
            "debug": {**debug, "planner_error": str(e)},
        }

    # Validate
    issues = validate_request(request)
    if issues:
        log.warning("Request validation issues: %s", issues)
        debug["validation_warnings"] = issues

    debug["parsed_request"] = request.model_dump()
    return {"request": request, "debug": debug}


def retrieve_candidates_node(state: GraphState) -> dict[str, Any]:
    """Node 2: Query DB for candidate dishes."""
    request = state.get("request")
    debug: dict[str, Any] = state.get("debug", {})
    db_path = debug.get("db_path", "./menu.db")

    # Edge case handling (T022)
    if request is None:
        return {"candidates": [], "error": state.get("error", "No request parsed")}
    if request.group_size == 0 or request.total_budget <= 0:
        return {
            "candidates": [],
            "error": "Invalid request: group_size must be > 0 and total_budget must be > 0",
            "debug": debug,
        }

    try:
        with MenuStore(db_path) as store:
            # Use default (reads from settings.TOP_K_RESTAURANTS) - T015
            candidates = store.get_candidate_dishes(request)
            # Populate restaurant_meta in state (T017)
            rest_ids = list({d.restaurant_id for d in candidates})
            restaurant_meta = store.get_restaurant_metadata(rest_ids)

            # Zero-candidate diagnostics (T020) — must be inside with block
            if not candidates:
                diagnostic = "no_matching_restaurants"
                all_restaurants = store.get_all_restaurants()
                open_restaurants = [r for r in all_restaurants if r.open_now]
                if not open_restaurants:
                    diagnostic = "no_open_restaurants"
                elif all(r.min_order > request.total_budget for r in open_restaurants):
                    diagnostic = "all_restaurants_exceed_budget"
                elif settings.ALLERGEN_FILTER_ENABLED:
                    diagnostic = "no_allergen_safe_dishes"

                log.info("Zero candidates: %s", diagnostic)
                return {
                    "candidates": [],
                    "error": diagnostic,
                    "debug": {**debug, "retrieval_diagnostic": diagnostic},
                }

            debug["candidate_count"] = len(candidates)
            debug["candidate_restaurants"] = list({d.restaurant_id for d in candidates})
            return {"candidates": candidates, "restaurant_meta": restaurant_meta, "debug": debug}
    except FileNotFoundError as e:
        log.error("Database file not found: %s", e)
        return {
            "candidates": [],
            "error": f"database_not_found: {db_path}",
            "debug": {**debug, "db_error": str(e)},
        }
    except sqlite3.OperationalError as e:
        log.error("Database operational error: %s", e)
        return {
            "candidates": [],
            "error": f"database_error: {e}",
            "debug": {**debug, "db_error": str(e)},
        }
    except sqlite3.DatabaseError as e:
        log.error("Database error: %s", e)
        return {
            "candidates": [],
            "error": f"database_error: {e}",
            "debug": {**debug, "db_error": str(e)},
        }
    except Exception as e:
        log.error("Unexpected error in retrieve_candidates_node: %s", e)
        return {
            "candidates": [],
            "error": f"database_error: {e}",
            "debug": {**debug, "db_error": str(e)},
        }


def solve_basket_node(state: GraphState) -> dict[str, Any]:
    """Node 3: Run OR-Tools solver."""
    request = state.get("request")
    candidates = state.get("candidates", [])
    debug: dict[str, Any] = state.get("debug", {})

    if request is None or not candidates:
        return {
            "solution": InfeasibleResult(
                feasible=False,
                reason_codes=["NO_CANDIDATES"],
                explanation="No candidate dishes available to solve.",
                suggested_relaxations=[],
            ),
            "debug": debug,
        }

    # Read restaurant_meta from state (T018) - no second DB connection
    restaurant_meta = state.get("restaurant_meta") or {}

    solution = solve_basket(request, candidates, restaurant_meta)
    debug["solver_feasible"] = solution.feasible
    if isinstance(solution, BasketSolution):
        debug["solver_total_cost"] = solution.total_cost
        debug["solver_dishes"] = [d.name for d in solution.selected_dishes]
    else:
        debug["solver_reasons"] = solution.reason_codes

    return {"solution": solution, "debug": debug}


def explain_node(state: GraphState) -> dict[str, Any]:
    """Node 4: Generate natural-language explanation via LLM."""
    from basket_reco.llm.openai_client import generate_explanation
    from basket_reco.llm.prompts import (
        EXPLAINER_INFEASIBLE_SYSTEM,
        EXPLAINER_SYSTEM,
        explainer_feasible_prompt,
        explainer_infeasible_prompt,
    )

    solution = state.get("solution")
    request = state.get("request")
    debug: dict[str, Any] = state.get("debug", {})

    if solution is None:
        return {"response_text": state.get("error", "An error occurred."), "debug": debug}

    request_summary = ""
    if request:
        request_summary = (
            f"Group of {request.group_size}, budget {request.total_budget} {request.currency}, "
            f"{'prefer single restaurant' if request.prefer_single_restaurant else 'any restaurants'}"
        )

    try:
        if isinstance(solution, BasketSolution) and solution.feasible:
            basket_json = solution.model_dump_json(indent=2)
            response_text = generate_explanation(
                EXPLAINER_SYSTEM,
                explainer_feasible_prompt(basket_json, request_summary),
            )
        else:
            inf = solution if isinstance(solution, InfeasibleResult) else InfeasibleResult(
                feasible=False, reason_codes=["UNKNOWN"], explanation="Unknown error"
            )
            inf_json = inf.model_dump_json(indent=2)
            response_text = generate_explanation(
                EXPLAINER_INFEASIBLE_SYSTEM,
                explainer_infeasible_prompt(inf_json, request_summary),
            )
    except Exception as e:
        log.error("Explainer failed: %s", e)
        # Fallback: generate a basic response without LLM
        response_text = _fallback_explanation(solution, request)
        debug["explainer_error"] = str(e)

    return {"response_text": response_text, "debug": debug}


def _fallback_explanation(
    solution: BasketSolution | InfeasibleResult | None,
    request: GroupMealRequest | None,
) -> str:
    """Generate a basic explanation without LLM."""
    if solution is None:
        return "Sorry, an error occurred processing your request."

    if isinstance(solution, BasketSolution) and solution.feasible:
        lines = ["Here's your meal basket!\n"]
        if solution.restaurant_names:
            lines.append(f"Restaurant(s): {', '.join(solution.restaurant_names)}")
        lines.append("")

        by_cat: dict[str, list[str]] = {}
        for d in solution.selected_dishes:
            cat = d.category.value.title() + "s"
            by_cat.setdefault(cat, []).append(f"  - {d.name} ({d.price} EGP)")

        for cat, items in by_cat.items():
            lines.append(f"{cat}:")
            lines.extend(items)

        lines.append("")
        if solution.person_assignments:
            lines.append("Main assignments:")
            for a in solution.person_assignments:
                diet_note = ""
                if a.dish.vegetarian:
                    diet_note = " [vegetarian]"
                if a.dish.vegan:
                    diet_note = " [vegan]"
                if a.dish.gluten_free:
                    diet_note += " [GF]"
                lines.append(f"  - {a.person_label}: {a.dish.name}{diet_note}")

        lines.append("")
        lines.append(f"Food cost: {solution.total_food_cost} EGP")
        lines.append(f"Delivery fee: {solution.delivery_fee} EGP")
        lines.append(f"Total: {solution.total_cost} EGP")

        if solution.estimated_delivery_mins:
            lines.append(f"Est. delivery: ~{solution.estimated_delivery_mins} min")

        lines.append("\nConstraint Checklist:")
        for k, v in solution.constraint_checklist.items():
            mark = "OK" if v else "FAIL"
            lines.append(f"  [{mark}] {k}")

        return "\n".join(lines)

    if isinstance(solution, InfeasibleResult):
        lines = [
            "Sorry, I couldn't find a meal basket that satisfies all your constraints.\n",
            f"Reason: {solution.explanation}\n",
        ]
        if solution.suggested_relaxations:
            lines.append("Suggestions to try:")
            for r in solution.suggested_relaxations:
                lines.append(f"  - {r.description}")
        return "\n".join(lines)

    return "An unexpected error occurred."


# ---------------------------------------------------------------------------
# Build graph
# ---------------------------------------------------------------------------

def build_graph() -> StateGraph:
    """Construct the LangGraph StateGraph."""
    graph = StateGraph(GraphState)

    graph.add_node("parse_request", parse_request_node)
    graph.add_node("retrieve_candidates", retrieve_candidates_node)
    graph.add_node("solve_basket", solve_basket_node)
    graph.add_node("explain", explain_node)

    graph.add_edge(START, "parse_request")
    graph.add_edge("parse_request", "retrieve_candidates")
    graph.add_edge("retrieve_candidates", "solve_basket")
    graph.add_edge("solve_basket", "explain")
    graph.add_edge("explain", END)

    return graph


def compile_graph() -> Any:
    """Build and compile the graph for execution."""
    graph = build_graph()
    return graph.compile()


def run_graph(
    user_text: str,
    db_path: str = "./menu.db",
    debug_mode: bool = False,
) -> dict[str, Any]:
    """Run the complete graph and return the final state."""
    app = compile_graph()
    initial_state: GraphState = {
        "user_text": user_text,
        "request": None,
        "candidates": [],
        "solution": None,
        "response_text": "",
        "debug": {"db_path": db_path},
        "error": None,
    }
    final_state = app.invoke(initial_state)
    return dict(final_state)


def run_graph_offline(
    request: GroupMealRequest,
    db_path: str = "./menu.db",
) -> dict[str, Any]:
    """Run the graph from a pre-parsed request (skips LLM planner).

    Useful for testing and offline usage.
    """
    debug: dict[str, Any] = {"db_path": db_path, "parsed_request": request.model_dump()}

    # Retrieve candidates and restaurant metadata in single connection
    try:
        with MenuStore(db_path) as store:
            candidates = store.get_candidate_dishes(request)
            rest_ids = list({d.restaurant_id for d in candidates})
            restaurant_meta = store.get_restaurant_metadata(rest_ids)
    except Exception as e:
        return {
            "response_text": f"Database error: {e}",
            "solution": None,
            "debug": debug,
        }

    debug["candidate_count"] = len(candidates)

    # Solve
    solution = solve_basket(request, candidates, restaurant_meta)
    debug["solver_feasible"] = solution.feasible

    # Fallback explanation (no LLM)
    response_text = _fallback_explanation(solution, request)

    return {
        "response_text": response_text,
        "solution": solution,
        "request": request,
        "candidates": candidates,
        "restaurant_meta": restaurant_meta,
        "debug": debug,
    }
