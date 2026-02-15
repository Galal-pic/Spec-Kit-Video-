"""OR-Tools CP-SAT solver for the basket selection problem."""

from __future__ import annotations

import math
from collections import defaultdict

from ortools.sat.python import cp_model

from basket_reco.schemas import (
    BasketSolution,
    Dish,
    DishAssignment,
    DishCategory,
    DietType,
    GroupMealRequest,
    InfeasibleResult,
    RelaxationSuggestion,
    Restaurant,
)
from basket_reco.utils.logging import get_logger
from basket_reco.utils.validation import is_dish_safe_for_person

log = get_logger(__name__)


def solve_basket(
    request: GroupMealRequest,
    candidates: list[Dish],
    restaurant_meta: dict[str, Restaurant],
) -> BasketSolution | InfeasibleResult:
    """Find an optimal basket satisfying all constraints using CP-SAT.

    Mains use binary selection + per-person assignment.
    Sides/drinks/desserts use integer quantities (can order multiples of the same item).
    """
    if not candidates:
        return _infeasible("No candidate dishes available", ["NO_CANDIDATES"], request)

    # Partition candidates by category
    by_cat: dict[DishCategory, list[int]] = defaultdict(list)
    for i, d in enumerate(candidates):
        by_cat[d.category].append(i)

    # Collect unique restaurant ids from candidates
    rest_ids = sorted({d.restaurant_id for d in candidates})
    rest_idx = {rid: j for j, rid in enumerate(rest_ids)}

    # Dishes per restaurant
    dishes_of_rest: dict[int, list[int]] = defaultdict(list)
    for i, d in enumerate(candidates):
        dishes_of_rest[rest_idx[d.restaurant_id]].append(i)

    model = cp_model.CpModel()
    n = len(candidates)
    nr = len(rest_ids)
    plan = request.category_plan
    num_people = request.group_size

    # ---------------------------------------------------------------
    # Decision variables
    # ---------------------------------------------------------------
    # Mains: binary (0/1) — each main is a distinct dish
    # Sides/drinks/desserts: integer (0..max_qty) — can order multiples
    max_shared_qty = max(num_people, 4)
    x: list[cp_model.IntVar] = []
    for i, d in enumerate(candidates):
        if d.category == DishCategory.MAIN:
            x.append(model.new_bool_var(f"x_{i}"))
        else:
            x.append(model.new_int_var(0, max_shared_qty, f"x_{i}"))

    r = [model.new_bool_var(f"r_{j}") for j in range(nr)]  # use restaurant j

    # Person-to-main assignment: a[p][mi]
    main_indices = by_cat.get(DishCategory.MAIN, [])
    a: list[list[cp_model.IntVar]] = []
    for p in range(num_people):
        row = []
        for _mi in main_indices:
            row.append(model.new_bool_var(f"a_{p}_{_mi}"))
        a.append(row)

    # ---------------------------------------------------------------
    # Constraints
    # ---------------------------------------------------------------

    # 1. Category counts (sum of quantities must match)
    _cat_map = {
        DishCategory.MAIN: plan.mains,
        DishCategory.SIDE: plan.sides,
        DishCategory.DRINK: plan.drinks,
        DishCategory.DESSERT: plan.desserts,
    }
    for cat, required_count in _cat_map.items():
        indices = by_cat.get(cat, [])
        if required_count > 0:
            model.add(sum(x[i] for i in indices) == required_count)
        else:
            for i in indices:
                model.add(x[i] == 0)

    # 2. Restaurant usage linking
    for i in range(n):
        j = rest_idx[candidates[i].restaurant_id]
        if candidates[i].category == DishCategory.MAIN:
            # Binary: x[i] <= r[j]
            model.add(x[i] <= r[j])
        else:
            # Integer qty: x[i] <= max_qty * r[j]
            model.add(x[i] <= max_shared_qty * r[j])

    for j in range(nr):
        if dishes_of_rest[j]:
            model.add(r[j] <= sum(x[i] for i in dishes_of_rest[j]))

    # 3. Single restaurant preference
    if request.prefer_single_restaurant:
        model.add(sum(r[j] for j in range(nr)) == 1)

    # 4. Budget constraint: food cost + delivery fees <= budget
    food_cost = sum(x[i] * candidates[i].price for i in range(n))
    delivery_cost = sum(r[j] * restaurant_meta[rest_ids[j]].delivery_fee
                        for j in range(nr)
                        if rest_ids[j] in restaurant_meta)
    model.add(food_cost + delivery_cost <= request.total_budget)

    # 5. Minimum order per restaurant
    for j in range(nr):
        rid = rest_ids[j]
        if rid in restaurant_meta:
            min_order = restaurant_meta[rid].min_order
            if min_order > 0:
                rest_food = sum(x[i] * candidates[i].price for i in dishes_of_rest[j])
                model.add(rest_food >= r[j] * min_order)

    # 6. Person-to-main assignment
    if plan.mains >= num_people and main_indices:
        # Each person gets exactly one main
        for p in range(num_people):
            model.add(sum(a[p][mi] for mi in range(len(main_indices))) == 1)

        # Each main can be assigned to at most one person
        for mi in range(len(main_indices)):
            model.add(sum(a[p][mi] for p in range(num_people)) <= 1)

        # Assignment implies selection
        for mi, i in enumerate(main_indices):
            for p in range(num_people):
                model.add(a[p][mi] <= x[i])

        # 7. Dietary constraints on assigned mains
        for p in range(num_people):
            person = request.people[p] if p < len(request.people) else request.people[-1]
            for mi, i in enumerate(main_indices):
                dish = candidates[i]

                if person.diet == DietType.VEGETARIAN and not dish.vegetarian:
                    model.add(a[p][mi] == 0)

                if person.diet == DietType.VEGAN and not dish.vegan:
                    model.add(a[p][mi] == 0)

                if person.strict_gluten_allergy:
                    if not dish.gluten_free or "gluten" in dish.allergens:
                        model.add(a[p][mi] == 0)

                for allergen in person.avoid_allergens:
                    if allergen in dish.allergens:
                        model.add(a[p][mi] == 0)

    # 8. Shared items allergen safety: must be allergen-safe for ALL.
    #    Dietary preferences (vegetarian/vegan) are only enforced on personal mains.
    all_avoid_allergens: set[str] = set()
    any_strict_gluten = False
    for person in request.people:
        all_avoid_allergens.update(person.avoid_allergens)
        if person.strict_gluten_allergy:
            any_strict_gluten = True
            all_avoid_allergens.add("gluten")

    shared_cats = [DishCategory.SIDE, DishCategory.DRINK, DishCategory.DESSERT]
    for cat in shared_cats:
        for i in by_cat.get(cat, []):
            dish = candidates[i]

            for allergen in all_avoid_allergens:
                if allergen in dish.allergens:
                    model.add(x[i] == 0)

            if any_strict_gluten:
                if not dish.gluten_free or "gluten" in dish.allergens:
                    model.add(x[i] == 0)

    # ---------------------------------------------------------------
    # Objective: maximize utility
    # ---------------------------------------------------------------
    scores: list[int] = []
    for i, d in enumerate(candidates):
        score = d.popularity
        if (request.soft_preferences.cuisines and
                d.restaurant_id in restaurant_meta):
            rest = restaurant_meta[d.restaurant_id]
            if rest.cuisine.lower() in [c.lower() for c in request.soft_preferences.cuisines]:
                score += 20
        if request.soft_preferences.spicy_preference is not None:
            diff = abs(d.spicy_level - request.soft_preferences.spicy_preference)
            score += max(0, 10 - diff * 5)
        scores.append(score)

    objective = sum(x[i] * scores[i] for i in range(n))
    objective -= sum(r[j] * restaurant_meta[rest_ids[j]].delivery_fee * 2
                     for j in range(nr)
                     if rest_ids[j] in restaurant_meta)
    model.maximize(objective)

    # ---------------------------------------------------------------
    # Solve
    # ---------------------------------------------------------------
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10.0
    status = solver.solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return _extract_solution(solver, x, a, r, candidates, main_indices,
                                 rest_ids, restaurant_meta, request)

    # Infeasible → diagnose
    return _diagnose_infeasibility(request, candidates, restaurant_meta)


def _extract_solution(
    solver: cp_model.CpSolver,
    x: list[cp_model.IntVar],
    a: list[list[cp_model.IntVar]],
    r: list[cp_model.IntVar],
    candidates: list[Dish],
    main_indices: list[int],
    rest_ids: list[str],
    restaurant_meta: dict[str, Restaurant],
    request: GroupMealRequest,
) -> BasketSolution:
    """Build BasketSolution from solver values."""
    selected: list[Dish] = []
    total_food = 0
    for i in range(len(candidates)):
        qty = solver.value(x[i])
        if qty > 0:
            # Add the dish once per quantity ordered
            for _ in range(qty):
                selected.append(candidates[i])
            total_food += qty * candidates[i].price

    # Person assignments (mains only)
    assignments: list[DishAssignment] = []
    for p in range(request.group_size):
        label = request.people[p].label if p < len(request.people) else f"Person {p + 1}"
        for mi, i in enumerate(main_indices):
            if p < len(a) and mi < len(a[p]) and solver.value(a[p][mi]):
                assignments.append(DishAssignment(
                    person_index=p,
                    person_label=label or f"Person {p + 1}",
                    dish=candidates[i],
                ))
                break

    # Restaurant totals
    used_rids: list[str] = []
    total_delivery = 0
    max_delivery_mins: int | None = None
    for j, rid in enumerate(rest_ids):
        if solver.value(r[j]):
            used_rids.append(rid)
            if rid in restaurant_meta:
                meta = restaurant_meta[rid]
                total_delivery += meta.delivery_fee
                if max_delivery_mins is None or meta.avg_delivery_mins > max_delivery_mins:
                    max_delivery_mins = meta.avg_delivery_mins

    total_cost = total_food + total_delivery
    rest_names = [restaurant_meta[rid].name for rid in used_rids if rid in restaurant_meta]

    # Constraint checklist
    checklist: dict[str, bool] = {
        "budget_ok": total_cost <= request.total_budget,
        "single_restaurant": len(used_rids) <= 1 if request.prefer_single_restaurant else True,
    }

    for p, person in enumerate(request.people):
        label = person.label or f"Person {p + 1}"
        assigned_main = next((a for a in assignments if a.person_index == p), None)
        if assigned_main:
            if person.diet == DietType.VEGETARIAN:
                checklist[f"{label}_vegetarian"] = assigned_main.dish.vegetarian
            if person.diet == DietType.VEGAN:
                checklist[f"{label}_vegan"] = assigned_main.dish.vegan
            if person.strict_gluten_allergy:
                checklist[f"{label}_gluten_safe"] = (
                    assigned_main.dish.gluten_free and "gluten" not in assigned_main.dish.allergens
                )

    return BasketSolution(
        feasible=True,
        selected_dishes=selected,
        person_assignments=assignments,
        total_food_cost=total_food,
        delivery_fee=total_delivery,
        total_cost=total_cost,
        restaurant_names=rest_names,
        estimated_delivery_mins=max_delivery_mins,
        constraint_checklist=checklist,
    )


def _diagnose_infeasibility(
    request: GroupMealRequest,
    candidates: list[Dish],
    restaurant_meta: dict[str, Restaurant],
) -> InfeasibleResult:
    """Try to identify why the problem is infeasible and suggest relaxations."""
    reasons: list[str] = []
    relaxations: list[RelaxationSuggestion] = []

    plan = request.category_plan
    mains = [d for d in candidates if d.category == DishCategory.MAIN]
    sides = [d for d in candidates if d.category == DishCategory.SIDE]
    drinks = [d for d in candidates if d.category == DishCategory.DRINK]
    desserts = [d for d in candidates if d.category == DishCategory.DESSERT]

    if len(mains) < plan.mains:
        reasons.append("NOT_ENOUGH_MAINS")

    veg_people = sum(1 for p in request.people if p.diet in (DietType.VEGETARIAN, DietType.VEGAN))
    veg_mains = [d for d in mains if d.vegetarian]
    if veg_people > 0 and len(veg_mains) < veg_people:
        reasons.append("NOT_ENOUGH_VEGETARIAN_MAINS")
        relaxations.append(RelaxationSuggestion(
            description="Allow multiple restaurants to find more vegetarian options",
            parameter="prefer_single_restaurant",
            current_value="true",
            suggested_value="false",
        ))

    gluten_people = sum(1 for p in request.people if p.strict_gluten_allergy)
    gf_mains = [d for d in mains if d.gluten_free and "gluten" not in d.allergens]
    if gluten_people > 0 and len(gf_mains) < gluten_people:
        reasons.append("NO_GLUTEN_FREE_MAINS")
        relaxations.append(RelaxationSuggestion(
            description="Allow multiple restaurants to find more gluten-free options",
            parameter="prefer_single_restaurant",
            current_value="true",
            suggested_value="false",
        ))

    # Rough budget check
    if mains:
        main_costs = sorted(d.price for d in mains)[:plan.mains]
        side_costs = sorted(d.price for d in sides)[:1] * plan.sides if sides else []
        drink_costs = sorted(d.price for d in drinks)[:1] * plan.drinks if drinks else []
        dessert_costs = sorted(d.price for d in desserts)[:1] * plan.desserts if desserts else []
        min_delivery = min((r.delivery_fee for r in restaurant_meta.values()), default=0)
        min_basket_cost = sum(main_costs) + sum(side_costs) + sum(drink_costs) + sum(dessert_costs) + min_delivery

        if min_basket_cost > request.total_budget:
            reasons.append("BUDGET_TOO_LOW")
            suggested_budget = int(math.ceil(min_basket_cost * 1.1 / 10) * 10)
            relaxations.append(RelaxationSuggestion(
                description=f"Increase budget to at least {suggested_budget} {request.currency}",
                parameter="total_budget",
                current_value=str(request.total_budget),
                suggested_value=str(suggested_budget),
            ))

    if request.prefer_single_restaurant and "BUDGET_TOO_LOW" not in reasons:
        reasons.append("SINGLE_RESTAURANT_TOO_RESTRICTIVE")
        relaxations.append(RelaxationSuggestion(
            description="Allow ordering from multiple restaurants",
            parameter="prefer_single_restaurant",
            current_value="true",
            suggested_value="false",
        ))

    if plan.drinks > 0:
        relaxations.append(RelaxationSuggestion(
            description="Reduce or remove drinks from the order",
            parameter="category_plan.drinks",
            current_value=str(plan.drinks),
            suggested_value="0",
        ))
    if plan.desserts > 0:
        relaxations.append(RelaxationSuggestion(
            description="Remove desserts from the order",
            parameter="category_plan.desserts",
            current_value=str(plan.desserts),
            suggested_value="0",
        ))

    if not reasons:
        reasons.append("UNKNOWN_INFEASIBILITY")

    explanation = (
        "Could not find a meal basket satisfying all constraints. "
        f"Issues identified: {', '.join(reasons)}."
    )

    return InfeasibleResult(
        feasible=False,
        reason_codes=reasons,
        explanation=explanation,
        suggested_relaxations=relaxations[:3],
    )


def _infeasible(
    explanation: str,
    reason_codes: list[str],
    request: GroupMealRequest,
) -> InfeasibleResult:
    return InfeasibleResult(
        feasible=False,
        reason_codes=reason_codes,
        explanation=explanation,
        suggested_relaxations=[],
    )
