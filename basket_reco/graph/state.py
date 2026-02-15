"""LangGraph state definition."""

from __future__ import annotations

from typing import Any, TypedDict

from basket_reco.schemas import (
    BasketSolution,
    Dish,
    GroupMealRequest,
    InfeasibleResult,
    Restaurant,
)


class GraphState(TypedDict, total=False):
    """State passed between LangGraph nodes."""

    user_text: str
    request: GroupMealRequest | None
    candidates: list[Dish]
    restaurant_meta: dict[str, Restaurant] | None  # Cached restaurant metadata
    solution: BasketSolution | InfeasibleResult | None
    response_text: str
    debug: dict[str, Any]
    error: str | None
