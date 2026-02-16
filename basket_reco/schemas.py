"""Pydantic models for the entire application."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class DietType(str, Enum):
    OMNIVORE = "omnivore"
    VEGETARIAN = "vegetarian"
    VEGAN = "vegan"


class AllergenType(str, Enum):
    GLUTEN = "gluten"
    DAIRY = "dairy"
    NUTS = "nuts"
    EGG = "egg"
    SOY = "soy"
    SESAME = "sesame"
    SEAFOOD = "seafood"


class DishCategory(str, Enum):
    MAIN = "main"
    SIDE = "side"
    DRINK = "drink"
    DESSERT = "dessert"


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class PersonConstraint(BaseModel):
    label: str = ""
    diet: DietType = DietType.OMNIVORE
    avoid_allergens: list[str] = Field(default_factory=list)
    strict_gluten_allergy: bool = False


class CategoryPlan(BaseModel):
    mains: int = 0
    sides: int = 0
    drinks: int = 0
    desserts: int = 0


class HardConstraints(BaseModel):
    require_allergen_known: bool = True


class SoftPreferences(BaseModel):
    cuisines: list[str] | None = None
    spicy_preference: int | None = None  # 0-3
    style_tags: list[str] | None = None  # e.g., "healthy", "comfort", "spicy"


class GroupMealRequest(BaseModel):
    raw_user_text: str = ""
    currency: str = "EGP"
    total_budget: int = 400
    prefer_single_restaurant: bool = True
    group_size: int = 1
    people: list[PersonConstraint] = Field(default_factory=list)
    category_plan: CategoryPlan = Field(default_factory=CategoryPlan)
    hard_constraints: HardConstraints = Field(default_factory=HardConstraints)
    soft_preferences: SoftPreferences = Field(default_factory=SoftPreferences)


# ---------------------------------------------------------------------------
# Data / DB models
# ---------------------------------------------------------------------------

class Restaurant(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    price_tier: int  # 1-3
    min_order: int
    delivery_fee: int
    avg_delivery_mins: int
    open_now: bool = True
    score: float = 0.0  # For ranking purposes


class Dish(BaseModel):
    dish_id: str
    restaurant_id: str
    restaurant_name: str = ""
    name: str
    category: DishCategory
    price: int
    vegetarian: bool
    vegan: bool
    gluten_free: bool
    allergens: list[str] = Field(default_factory=list)
    spicy_level: int = 0
    calories: int = 0
    popularity: int = 0
    tags: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Solution models
# ---------------------------------------------------------------------------

class DishAssignment(BaseModel):
    person_index: int
    person_label: str
    dish: Dish


class BasketSolution(BaseModel):
    feasible: bool = True
    selected_dishes: list[Dish] = Field(default_factory=list)
    person_assignments: list[DishAssignment] = Field(default_factory=list)
    total_food_cost: int = 0
    delivery_fee: int = 0
    total_cost: int = 0
    restaurant_names: list[str] = Field(default_factory=list)
    estimated_delivery_mins: int | None = None
    constraint_checklist: dict[str, bool] = Field(default_factory=dict)


class RelaxationSuggestion(BaseModel):
    description: str
    parameter: str
    current_value: str
    suggested_value: str


class InfeasibleResult(BaseModel):
    feasible: bool = False
    reason_codes: list[str] = Field(default_factory=list)
    explanation: str = ""
    suggested_relaxations: list[RelaxationSuggestion] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Graph / API response
# ---------------------------------------------------------------------------

class ChatResponse(BaseModel):
    response_text: str = ""
    solution: BasketSolution | InfeasibleResult | None = None
    debug: dict[str, Any] = Field(default_factory=dict)
