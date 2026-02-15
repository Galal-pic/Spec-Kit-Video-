"""FastAPI server for the basket recommender."""

from __future__ import annotations

import re
from typing import Any
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from basket_reco.config import settings

app = FastAPI(title="Basket Recommender API", version="0.1.0")

# In-memory session store (MVP)
_sessions: dict[str, list[dict[str, Any]]] = {}


class ChatRequest(BaseModel):
    text: str
    session_id: str = "default"


class ChatResponseModel(BaseModel):
    response: str
    debug: dict[str, Any] = {}


@app.on_event("startup")
async def startup() -> None:
    """Ensure DB exists on startup."""
    db_path = settings.DB_PATH
    if not Path(db_path).exists():
        from basket_reco.data.generate_synth_data import generate, write_to_sqlite
        restaurants, dishes = generate(seed=settings.DEFAULT_SEED)
        write_to_sqlite(restaurants, dishes, db_path)


def _run_offline(user_text: str, db_path: str) -> dict:
    """Offline mode: use simple heuristic parsing instead of LLM."""
    from basket_reco.graph.build_graph import run_graph_offline
    from basket_reco.schemas import (
        CategoryPlan,
        GroupMealRequest,
        HardConstraints,
        PersonConstraint,
        DietType,
        SoftPreferences,
    )

    text_lower = user_text.lower()

    # Extract group size
    group_size = 1
    size_match = re.search(r'(\d+)\s*people', text_lower)
    if size_match:
        group_size = int(size_match.group(1))

    # Extract budget
    budget = settings.DEFAULT_BUDGET
    budget_match = re.search(r'budget\s*(\d+)', text_lower)
    if budget_match:
        budget = int(budget_match.group(1))

    # Count vegetarians
    veg_count = 0
    veg_match = re.search(r'(\d+)\s*vegetarian', text_lower)
    if veg_match:
        veg_count = int(veg_match.group(1))

    # Check for gluten allergy
    gluten_count = 0
    if 'gluten' in text_lower:
        gluten_match = re.search(r'(\d+)\s*gluten', text_lower)
        gluten_count = int(gluten_match.group(1)) if gluten_match else 1

    # Build people list
    people: list[PersonConstraint] = []
    for i in range(veg_count):
        people.append(PersonConstraint(
            label=f"Person {len(people) + 1}",
            diet=DietType.VEGETARIAN,
        ))
    for i in range(gluten_count):
        people.append(PersonConstraint(
            label=f"Person {len(people) + 1}",
            strict_gluten_allergy=True,
            avoid_allergens=["gluten"],
        ))
    while len(people) < group_size:
        people.append(PersonConstraint(
            label=f"Person {len(people) + 1}",
            diet=DietType.OMNIVORE,
        ))

    prefer_single = 'one restaurant' in text_lower or 'single restaurant' in text_lower
    if 'prefer' not in text_lower and 'restaurant' not in text_lower:
        prefer_single = True

    request = GroupMealRequest(
        raw_user_text=user_text,
        total_budget=budget,
        prefer_single_restaurant=prefer_single,
        group_size=group_size,
        people=people,
        category_plan=CategoryPlan(
            mains=group_size,
            sides=max(1, group_size // 2),
            drinks=group_size,
            desserts=0,
        ),
        hard_constraints=HardConstraints(require_allergen_known=True),
        soft_preferences=SoftPreferences(),
    )

    return run_graph_offline(request, db_path=db_path)


@app.post("/chat", response_model=ChatResponseModel)
async def chat(req: ChatRequest) -> ChatResponseModel:
    """Process a meal request and return a recommendation."""
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Empty request text")

    try:
        if settings.has_openai_key:
            from basket_reco.graph.build_graph import run_graph
            result = run_graph(req.text, db_path=settings.DB_PATH)
        else:
            result = _run_offline(req.text, settings.DB_PATH)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    # Track session
    _sessions.setdefault(req.session_id, []).append({
        "text": req.text,
        "response": result.get("response_text", ""),
    })

    return ChatResponseModel(
        response=result.get("response_text", "No response generated."),
        debug=result.get("debug", {}),
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


def main() -> None:
    """Run the server with uvicorn."""
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
