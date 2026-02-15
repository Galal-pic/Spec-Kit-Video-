"""Validation helpers for schemas and data consistency."""

from __future__ import annotations

from basket_reco.schemas import DietType, GroupMealRequest


def validate_request(req: GroupMealRequest) -> list[str]:
    """Return a list of warning/error messages. Empty means valid."""
    issues: list[str] = []

    if req.group_size < 1:
        issues.append("group_size must be >= 1")

    if len(req.people) != req.group_size:
        issues.append(
            f"people list length ({len(req.people)}) != group_size ({req.group_size})"
        )

    if req.total_budget < 1:
        issues.append("total_budget must be > 0")

    if req.category_plan.mains < req.group_size:
        issues.append(
            f"mains ({req.category_plan.mains}) < group_size ({req.group_size}); "
            "some people won't get a main"
        )

    for i, p in enumerate(req.people):
        if p.diet == DietType.VEGAN and p.strict_gluten_allergy:
            pass  # valid combo
        if p.strict_gluten_allergy and "gluten" not in p.avoid_allergens:
            # auto-fix: add gluten to avoid list
            p.avoid_allergens.append("gluten")

    return issues


def is_dish_safe_for_person(
    dish_allergens: list[str],
    dish_gluten_free: bool,
    dish_vegetarian: bool,
    dish_vegan: bool,
    person_diet: DietType,
    person_avoid_allergens: list[str],
    person_strict_gluten: bool,
) -> bool:
    """Check if a dish is safe for a person given their constraints."""
    # Diet check
    if person_diet == DietType.VEGETARIAN and not dish_vegetarian:
        return False
    if person_diet == DietType.VEGAN and not dish_vegan:
        return False

    # Gluten allergy: both allergens list AND gluten_free flag
    if person_strict_gluten:
        if not dish_gluten_free:
            return False
        if "gluten" in dish_allergens:
            return False

    # Other allergens
    for allergen in person_avoid_allergens:
        if allergen in dish_allergens:
            return False

    return True
