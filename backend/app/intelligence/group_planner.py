"""AI Group Meal Planner reusing the deterministic Smart Combo Optimizer (Phase 7C)."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.auth.constants import normalize_allergens, normalize_city, normalize_diet
from app.commerce.categories import infer_dish_category
from app.commerce.eta import ETA_METHOD_NOTE, calculate_eta_minutes, resolve_user_coordinates
from app.commerce.repository import (
    get_dishes_for_restaurants,
    get_profile_for_user,
    get_restaurant_by_id,
    get_restaurants_by_city,
)
from app.database.models import Dish, User
from app.guardrails.allergens import ALLERGEN_SAFETY_DISCLAIMER, is_dish_allergen_safe
from app.guardrails.dietary import _DIET_STRICTNESS_ORDER, is_dish_diet_compatible
from app.intelligence.combo_optimizer import (
    _normalize_role,
    _select_restaurant_candidates,
    resolve_effective_safety,
)
from app.intelligence.schemas import (
    ComboAddItemIn,
    ComboItemOut,
    GroupMemberSelection,
    GroupMemberSpec,
    GroupPlanOption,
    GroupPlanRequest,
    GroupPlanResponse,
    SafeAlternativeSuggestion,
)

_COUNT_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_BUDGET_RE = re.compile(r"(?:budget|under|below|within|₹|rs\.?)\s*([\d,]{2,6})", re.I)
_ALLERGEN_RE = re.compile(
    r"(?:no|without|avoid|allergic\s+to|allergy|free\s+of)\s*[:\-]?\s*(peanuts?|dairy|milk|gluten|wheat|soy|soya|egg|eggs|tree\s*nuts?|cashews?|almonds?|walnuts?|shellfish|shrimp|prawns?|fish)",
    re.I,
)
_ALLERGEN_NOUN_RE = re.compile(
    r"(peanuts?|dairy|milk|gluten|wheat|soy|soya|egg|eggs|tree\s*nuts?|cashews?|almonds?|walnuts?|shellfish|shrimp|prawns?|fish)\s+allerg",
    re.I,
)


def parse_group_natural_query(req: GroupPlanRequest) -> GroupPlanRequest:
    """Populate structured group fields from natural_query when members are omitted."""
    q = (req.natural_query or "").strip()
    if not q:
        return req
    low = q.lower()

    people = req.people_count
    m_people = re.search(r"\b(\d+|two|three|four|five|six)\s+people\b", low)
    if m_people:
        raw_n = m_people.group(1)
        people = int(raw_n) if raw_n.isdigit() else _COUNT_WORDS.get(raw_n, people)

    budget = req.total_budget
    if budget is None:
        m_b = _BUDGET_RE.search(q)
        if m_b:
            val = int(m_b.group(1).replace(",", ""))
            if 50 <= val <= 50000:
                budget = val

    found_allergens: list[str] = []
    for m in _ALLERGEN_RE.finditer(low):
        found_allergens.append(m.group(1))
    for m in _ALLERGEN_NOUN_RE.finditer(low):
        found_allergens.append(m.group(1))

    members = list(req.members)
    if not members:
        # Parse diet counts like "two jain and two vegetarian"
        parsed_diets: list[str] = []
        for count_tok, diet_tok in re.findall(
            r"\b(\d+|one|two|three|four|five|six)\s+(jain|vegetarian|veg|eggetarian|non-veg|nonveg)\b",
            low,
        ):
            cnt = int(count_tok) if count_tok.isdigit() else _COUNT_WORDS.get(count_tok, 1)
            norm_d = "nonveg" if "non" in diet_tok else ("veg" if diet_tok == "vegetarian" else diet_tok)
            parsed_diets.extend([norm_d] * cnt)

        if parsed_diets:
            people = max(people, len(parsed_diets))
            for idx in range(people):
                d = parsed_diets[idx] if idx < len(parsed_diets) else None
                members.append(
                    GroupMemberSpec(
                        name=f"Guest {idx + 1}",
                        diet=d,
                        allergens=found_allergens if idx == 0 else [],
                    )
                )
        else:
            for idx in range(people):
                members.append(
                    GroupMemberSpec(
                        name=f"Guest {idx + 1}",
                        allergens=found_allergens if idx == 0 else [],
                    )
                )

    return req.model_copy(
        update={
            "people_count": min(12, max(1, len(members) or people)),
            "members": members,
            "total_budget": budget,
        }
    )


def _stricter_diet(diet_a: str, diet_b: str | None) -> str:
    if not diet_b:
        return diet_a
    d_b = normalize_diet(diet_b)
    return d_b if _DIET_STRICTNESS_ORDER.get(d_b, 3) < _DIET_STRICTNESS_ORDER.get(diet_a, 3) else diet_a


def _dish_to_combo_item(dish: Dish, cuisine: str, quantity: int = 1) -> ComboItemOut:
    cat, cat_src = infer_dish_category(dish.name, cuisine)
    return ComboItemOut(
        dish_id=dish.id,
        dish_name=dish.name,
        category=cat,
        category_source=cat_src,
        quantity=quantity,
        unit_price=dish.price,
        line_total=dish.price * quantity,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=list(dish.allergens or []),
        rating=dish.rating,
        prep_minutes=dish.prep_minutes,
    )


def plan_group_meal(
    db: Session,
    user: User,
    raw_req: GroupPlanRequest,
) -> GroupPlanResponse:
    """Plan a single-restaurant group meal respecting account + all member safety rules."""
    profile = get_profile_for_user(db, user.id)
    if profile is None:
        raise ValueError("User profile not found")

    req = parse_group_natural_query(raw_req)
    city = normalize_city(req.city or profile.city)
    account_diet, account_canon, account_unsup = resolve_effective_safety(profile)

    members = list(req.members)
    while len(members) < req.people_count:
        members.append(GroupMemberSpec(name=f"Guest {len(members) + 1}"))
    members = members[: req.people_count]

    # Collect conservative group-wide allergen exclusions for shared items
    group_canon = set(account_canon)
    group_unsup = set(account_unsup)
    member_safety: list[tuple[GroupMemberSpec, str, list[str], list[str]]] = []
    for m in members:
        m_diet = _stricter_diet(account_diet, m.diet)
        m_canon, m_unsup = normalize_allergens(m.allergens)
        eff_canon = sorted(set(account_canon) | set(m_canon))
        eff_unsup = sorted(set(account_unsup) | set(m_unsup))
        group_canon.update(eff_canon)
        group_unsup.update(eff_unsup)
        member_safety.append((m, m_diet, eff_canon, eff_unsup))

    # Strictest diet for shared items
    shared_diet = account_diet
    for _, m_diet, _, _ in member_safety:
        shared_diet = _stricter_diet(shared_diet, m_diet)

    all_group_canon = sorted(group_canon)
    all_group_unsup = sorted(group_unsup)
    budget_limit = req.total_budget if req.total_budget is not None else profile.default_budget

    user_lat, user_lng, _ = resolve_user_coordinates(city, profile.lat, profile.lng)
    if req.restaurant_id:
        rest = get_restaurant_by_id(db, req.restaurant_id)
        restaurants = [rest] if rest and rest.is_open and rest.city == city else []
    else:
        restaurants = get_restaurants_by_city(db, city, only_open=True)

    selected_rests = _select_restaurant_candidates(
        restaurants,
        user_lat=user_lat,
        user_lng=user_lng,
        cuisine_hint=req.cuisine,
        meal_keyword=None,
        fastest_bias=False,
    )
    dishes = get_dishes_for_restaurants(db, [r.id for r, _ in selected_rests])
    dishes_by_rest: dict[str, list[Dish]] = {}
    for d in dishes:
        dishes_by_rest.setdefault(d.restaurant_id, []).append(d)

    plans: list[GroupPlanOption] = []
    for rest, dist_km in selected_rests:
        rest_dishes = dishes_by_rest.get(rest.id, [])
        # Account-level safety filter applies to ENTIRE cart
        account_safe = [
            d
            for d in rest_dishes
            if is_dish_diet_compatible(account_diet, d.veg_type, d.jain_friendly)
            and is_dish_allergen_safe(account_canon, account_unsup, list(d.allergens or []))
        ]
        if not account_safe:
            continue

        # Assign one compatible main/dish per member, respecting group allergens conservatively
        member_selections: list[GroupMemberSelection] = []
        total_cost = 0
        max_prep = 0
        used_dish_counts: dict[str, int] = {}
        feasible_rest = True

        for idx, (m, m_diet, _m_canon, _m_unsup) in enumerate(member_safety):
            # Apply union of group allergens conservatively so shared table stays safe
            candidates = [
                d
                for d in account_safe
                if is_dish_diet_compatible(m_diet, d.veg_type, d.jain_friendly)
                and is_dish_allergen_safe(all_group_canon, all_group_unsup, list(d.allergens or []))
                and (m.per_person_budget is None or d.price <= m.per_person_budget)
            ]
            if not candidates:
                feasible_rest = False
                break

            eta_ok = [
                d
                for d in candidates
                if req.max_eta is None or calculate_eta_minutes(d.prep_minutes, dist_km) <= req.max_eta
            ]
            if not eta_ok:
                feasible_rest = False
                break

            target_spice = m.spice_preference if m.spice_preference is not None else req.spice_preference
            eta_ok.sort(
                key=lambda d: (
                    used_dish_counts.get(d.id, 0),
                    abs(d.spice_level - target_spice) if target_spice is not None else 0,
                    d.price if budget_limit else 0,
                    -d.rating,
                    d.id,
                )
            )
            chosen_dish = eta_ok[0]
            if budget_limit is not None and total_cost + chosen_dish.price > budget_limit:
                # Try cheapest compatible dish
                cheapest = min(eta_ok, key=lambda d: (d.price, -d.rating))
                if total_cost + cheapest.price > budget_limit:
                    feasible_rest = False
                    break
                chosen_dish = cheapest

            used_dish_counts[chosen_dish.id] = used_dish_counts.get(chosen_dish.id, 0) + 1
            total_cost += chosen_dish.price
            max_prep = max(max_prep, chosen_dish.prep_minutes)
            item_out = _dish_to_combo_item(chosen_dish, rest.cuisine, 1)
            member_selections.append(
                GroupMemberSelection(
                    member_name=m.name,
                    effective_diet=m_diet,
                    excluded_allergens=all_group_canon + all_group_unsup,
                    items=[item_out],
                    member_total=chosen_dish.price,
                )
            )

        if not feasible_rest:
            continue

        # Optionally add 1-2 shared items (bread/starter/dessert) if budget permits
        shared_items: list[ComboItemOut] = []
        if req.include_shared_items:
            shared_pool = [
                d
                for d in account_safe
                if is_dish_diet_compatible(shared_diet, d.veg_type, d.jain_friendly)
                and is_dish_allergen_safe(all_group_canon, all_group_unsup, list(d.allergens or []))
                and (req.max_eta is None or calculate_eta_minutes(d.prep_minutes, dist_km) <= req.max_eta)
            ]
            shared_roles_seen: set[str] = set()
            shared_pool.sort(key=lambda d: (-d.rating, d.price, d.id))
            for d in shared_pool:
                cat, _ = infer_dish_category(d.name, rest.cuisine)
                role = _normalize_role(cat)
                if role not in {"bread", "starter", "dessert", "beverage"} or role in shared_roles_seen:
                    continue
                if budget_limit is not None and total_cost + d.price > budget_limit:
                    continue
                shared_roles_seen.add(role)
                total_cost += d.price
                max_prep = max(max_prep, d.prep_minutes)
                shared_items.append(_dish_to_combo_item(d, rest.cuisine, 1))
                if len(shared_items) >= 2:
                    break

        # Aggregate cart items
        agg: dict[str, int] = {}
        for ms in member_selections:
            for it in ms.items:
                agg[it.dish_id] = agg.get(it.dish_id, 0) + it.quantity
        for sit in shared_items:
            agg[sit.dish_id] = agg.get(sit.dish_id, 0) + sit.quantity

        eta_minutes = calculate_eta_minutes(max_prep, dist_km)
        remaining = (budget_limit - total_cost) if budget_limit is not None else None
        plans.append(
            GroupPlanOption(
                label="Best Group Match" if not plans else f"Alternative Group Option {len(plans) + 1}",
                restaurant_id=rest.id,
                restaurant_name=rest.name,
                cuisine=rest.cuisine,
                restaurant_rating=rest.rating,
                eta_minutes=eta_minutes,
                eta_note=ETA_METHOD_NOTE,
                member_selections=member_selections,
                shared_items=shared_items,
                all_items=[ComboAddItemIn(dish_id=k, quantity=v) for k, v in sorted(agg.items())],
                total_price=total_cost,
                budget_limit=budget_limit,
                remaining_budget=remaining,
                group_excluded_allergens=all_group_canon + all_group_unsup,
                compatibility_note=(
                    f"Satisfies account diet ({account_diet}) and all {len(members)} member constraints "
                    f"from a single open restaurant."
                ),
                cross_contamination_note=ALLERGEN_SAFETY_DISCLAIMER,
            )
        )
        if len(plans) >= 2:
            break

    if not plans:
        limiting = [
            f"Could not find a single open restaurant in {city} satisfying all {len(members)} members' "
            f"dietary/allergen rules"
            + (f" within ₹{budget_limit}" if budget_limit else "")
            + (f" and {req.max_eta} mins" if req.max_eta else "")
            + "."
        ]
        alts: list[SafeAlternativeSuggestion] = []
        for rest, dist_km in selected_rests[:3]:
            for d in dishes_by_rest.get(rest.id, []):
                if is_dish_diet_compatible(shared_diet, d.veg_type, d.jain_friendly) and is_dish_allergen_safe(
                    all_group_canon, all_group_unsup, list(d.allergens or [])
                ):
                    eta = calculate_eta_minutes(d.prep_minutes, dist_km)
                    alts.append(
                        SafeAlternativeSuggestion(
                            reason="group_safe_dish",
                            restaurant_id=rest.id,
                            restaurant_name=rest.name,
                            dish_id=d.id,
                            dish_name=d.name,
                            price=d.price,
                            eta_minutes=eta,
                            explanation=f"Compatible with strictest group diet ({shared_diet}) & all group allergens at ₹{d.price}.",
                        )
                    )
                    break
        return GroupPlanResponse(
            feasible=False,
            city=city,
            people_count=len(members),
            account_diet=account_diet,
            group_excluded_allergens=all_group_canon + all_group_unsup,
            budget_limit=budget_limit,
            plans=[],
            limiting_constraints=limiting,
            impossible_reason=limiting[0],
            safe_alternatives=alts,
        )

    return GroupPlanResponse(
        feasible=True,
        city=city,
        people_count=len(members),
        account_diet=account_diet,
        group_excluded_allergens=all_group_canon + all_group_unsup,
        budget_limit=budget_limit,
        plans=plans,
    )
