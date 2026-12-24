"""Deterministic bounded constrained optimization engine for Genie Smart Combos (Phase 7B)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.auth.constants import normalize_allergens, normalize_city, normalize_diet
from app.commerce.categories import infer_dish_category
from app.commerce.eta import ETA_METHOD_NOTE, calculate_eta_minutes, haversine_km, resolve_user_coordinates
from app.commerce.repository import (
    get_cart_with_items,
    get_dishes_for_restaurants,
    get_profile_for_user,
    get_restaurant_by_id,
    get_restaurants_by_city,
)
from app.database.models import Dish, Restaurant, User, UserProfile
from app.guardrails.allergens import ALLERGEN_SAFETY_DISCLAIMER, is_dish_allergen_safe
from app.guardrails.dietary import _DIET_STRICTNESS_ORDER, is_dish_diet_compatible
from app.intelligence.schemas import (
    ComboItemOut,
    ComboOption,
    ComboRequest,
    ComboResponse,
    SafeAlternativeSuggestion,
)

_BUDGET_RE = re.compile(r"(?:under|below|within|max|budget|₹|rs\.?)\s*(\d{2,5})", re.I)
_ETA_RE = re.compile(r"(?:within|under|in)\s*(\d{1,3})\s*(?:min|mins|minutes)", re.I)
_SERVINGS_MAP = {"two": 2, "2": 2, "three": 3, "3": 3, "four": 4, "4": 4}
_FOR_N_RE = re.compile(r"\bfor\s+(two|2|three|3|four|4)\b", re.I)
_ALLERGEN_RE = re.compile(
    r"(?:no|without|avoid|allergic\s+to|free\s+of)\s+(peanuts?|dairy|milk|gluten|wheat|soy|soya|egg|eggs|tree\s*nuts?|cashews?|almonds?|walnuts?|shellfish|shrimp|prawns?|fish)",
    re.I,
)

_MAX_CANDIDATE_RESTAURANTS = 25
_MAX_DISHES_PER_CATEGORY = 6
_MAX_GENERAL_CANDIDATES = 18


@dataclass(frozen=True)
class _EligibleDish:
    dish: Dish
    category: str
    category_source: str
    eta_minutes: int
    role: str  # main | bread | dessert | starter | beverage | rice_biryani


@dataclass
class _ComboCandidate:
    restaurant: Restaurant
    dist_km: float
    eta_minutes: int
    items: list[tuple[_EligibleDish, int]]
    total_price: int
    avg_rating: float
    variety_categories: list[str]
    spice_match_score: float
    cuisine_match_score: float
    overall_score: float
    value_score: float

    def signature(self) -> tuple[str, tuple[tuple[str, int], ...]]:
        return (
            self.restaurant.id,
            tuple(sorted((ed.dish.id, qty) for ed, qty in self.items)),
        )


def _normalize_role(inferred_cat: str) -> str:
    low = inferred_cat.lower()
    if low in {"bread", "dessert", "starter", "beverage", "rice_biryani"}:
        return low
    return "main"


def _parse_combo_query(req: ComboRequest) -> dict[str, Any]:
    """Conservatively parse natural-language combo hints without overriding explicit fields."""
    q = (req.query or "").strip()
    low = q.lower()

    budget = req.budget
    if budget is None and q:
        m = _BUDGET_RE.search(q)
        if m:
            val = int(m.group(1))
            if 50 <= val <= 50000:
                budget = val

    max_eta = req.max_eta
    if max_eta is None and q:
        m = _ETA_RE.search(q)
        if m:
            val = int(m.group(1))
            if 5 <= val <= 180:
                max_eta = val

    diet = req.diet
    if diet is None and q:
        if re.search(r"\bjain\b", low):
            diet = "jain"
        elif re.search(r"\b(veg|vegetarian)\b", low):
            diet = "veg"
        elif re.search(r"\beggetarian\b", low):
            diet = "eggetarian"

    allergens = list(req.allergens or [])
    if q:
        for m in _ALLERGEN_RE.finditer(low):
            allergens.append(m.group(1))

    min_spice = req.min_spice
    max_spice = req.max_spice
    if req.spice_level is not None:
        min_spice = max(0, req.spice_level - 1) if min_spice is None else min_spice
        max_spice = min(5, req.spice_level + 1) if max_spice is None else max_spice
    elif q:
        if any(w in low for w in ("spicy", "teekha", "hot")):
            min_spice = 3 if min_spice is None else min_spice
        elif any(w in low for w in ("mild", "less spicy", "kam teekha", "non-spicy")):
            max_spice = 2 if max_spice is None else max_spice

    required_cats = [c.strip().lower() for c in req.required_categories if c.strip()]
    if not required_cats and q:
        if any(w in low for w in ("main course", "main", "curry", "gravy", "sabzi", "dal")):
            required_cats.append("main")
        if any(w in low for w in ("bread", "roti", "naan", "paratha", "kulcha")):
            required_cats.append("bread")
        if any(w in low for w in ("dessert", "sweet", "jamun", "halwa", "ice cream", "kheer")):
            required_cats.append("dessert")
        if any(w in low for w in ("starter", "appetizer", "tikka", "chaat", "samosa")):
            required_cats.append("starter")
        if any(w in low for w in ("drink", "beverage", "lassi", "chai", "coffee", "juice")):
            required_cats.append("beverage")
        if any(w in low for w in ("rice", "biryani", "pulao")):
            required_cats.append("rice_biryani")

    servings = req.servings
    if servings == 1 and q:
        m = _FOR_N_RE.search(low)
        if m:
            servings = _SERVINGS_MAP.get(m.group(1).lower(), 1)

    cuisine = req.cuisine
    if not cuisine and q:
        for known in ("south indian", "north indian", "chinese", "italian", "desserts", "street food", "biryani", "cafe", "bakery", "healthy"):
            if known in low:
                cuisine = known
                break

    meal_keyword: str | None = None
    if "breakfast" in low:
        meal_keyword = "breakfast"
    elif "dinner" in low:
        meal_keyword = "dinner"
    elif "lunch" in low:
        meal_keyword = "lunch"

    return {
        "budget": budget,
        "max_eta": max_eta,
        "diet": diet,
        "allergens": allergens,
        "min_spice": min_spice,
        "max_spice": max_spice,
        "required_categories": required_cats,
        "servings": servings,
        "cuisine": cuisine,
        "meal_keyword": meal_keyword,
        "fastest_bias": any(w in low for w in ("fastest", "quick", "quickest", "asap", "urgent")),
        "require_complete_meal": bool(re.search(r"\b(complete|full)\b", low)),
    }


def resolve_effective_safety(
    profile: UserProfile,
    *,
    requested_diet: str | None = None,
    requested_allergens: list[str] | None = None,
) -> tuple[str, list[str], list[str]]:
    """Return (effective_diet, canonical_allergens, unsupported_allergens) without weakening profile."""
    prof_diet = profile.diet.lower()
    effective_diet = prof_diet
    if requested_diet:
        req_d = normalize_diet(requested_diet)
        if _DIET_STRICTNESS_ORDER.get(req_d, 3) <= _DIET_STRICTNESS_ORDER.get(prof_diet, 3):
            effective_diet = req_d

    canon_req, unsup_req = normalize_allergens(requested_allergens or [])
    canon_all = sorted(set(profile.allergens or []) | set(canon_req))
    unsup_all = sorted(set(profile.unsupported_allergens or []) | set(unsup_req))
    return effective_diet, canon_all, unsup_all


def _select_restaurant_candidates(
    restaurants: list[Restaurant],
    *,
    user_lat: float,
    user_lng: float,
    cuisine_hint: str | None,
    meal_keyword: str | None,
    fastest_bias: bool,
) -> list[tuple[Restaurant, float]]:
    scored: list[tuple[float, Restaurant, float]] = []
    for r in restaurants:
        dist = haversine_km(user_lat, user_lng, r.lat, r.lng)
        c_match = 1.0 if cuisine_hint and cuisine_hint.lower() in r.cuisine.lower() else 0.0
        b_match = 0.0
        if meal_keyword == "breakfast" and any(
            k in r.cuisine.lower() or k in r.name.lower()
            for k in ("south indian", "cafe", "bakery", "breakfast", "tiffin")
        ):
            b_match = 0.8
        score = r.rating + (1.5 * c_match) + b_match - (0.08 * dist if fastest_bias else 0.03 * dist)
        scored.append((score, r, dist))
    scored.sort(key=lambda x: (-x[0], x[1].id))
    return [(r, dist) for _, r, dist in scored[:_MAX_CANDIDATE_RESTAURANTS]]


def _bounded_required_combos(
    eligible: list[_EligibleDish],
    required_roles: list[str],
    *,
    budget: int | None,
    servings: int,
) -> list[list[tuple[_EligibleDish, int]]]:
    """Bounded DFS over required category slots (1..4 slots)."""
    by_role: dict[str, list[_EligibleDish]] = {}
    for ed in eligible:
        by_role.setdefault(ed.role, []).append(ed)
    for role_list in by_role.values():
        role_list.sort(key=lambda x: (-x.dish.rating, x.dish.price, x.dish.id))

    slots = required_roles[:4]
    if any(not by_role.get(role) for role in slots):
        return []

    results: list[list[tuple[_EligibleDish, int]]] = []
    qty_for_main = min(3, max(1, servings))

    def dfs(idx: int, current: list[tuple[_EligibleDish, int]], cost: int, used_ids: set[str]) -> None:
        if len(results) >= 12:
            return
        if idx == len(slots):
            results.append(list(current))
            return
        role = slots[idx]
        candidates = by_role[role][:_MAX_DISHES_PER_CATEGORY]
        qty = qty_for_main if role in {"main", "rice_biryani"} and servings > 1 else 1
        for ed in candidates:
            if ed.dish.id in used_ids:
                continue
            added_cost = ed.dish.price * qty
            if budget is not None and cost + added_cost > budget:
                # Fallback to qty=1 if servings>1 exceeded budget
                if qty > 1 and (cost + ed.dish.price) <= budget:
                    qty_use = 1
                    added_cost = ed.dish.price
                else:
                    continue
            else:
                qty_use = qty
            used_ids.add(ed.dish.id)
            current.append((ed, qty_use))
            dfs(idx + 1, current, cost + added_cost, used_ids)
            current.pop()
            used_ids.remove(ed.dish.id)

    dfs(0, [], 0, set())
    return results


def _bounded_general_combos(
    eligible: list[_EligibleDish],
    *,
    budget: int | None,
    servings: int,
    require_complete_meal: bool = False,
) -> list[list[tuple[_EligibleDish, int]]]:
    """Bounded knapsack-style search for balanced meal combinations."""
    by_role: dict[str, list[_EligibleDish]] = {}
    for ed in eligible:
        by_role.setdefault(ed.role, []).append(ed)
    pool: list[_EligibleDish] = []
    for role in ("main", "rice_biryani", "bread", "starter", "beverage", "dessert"):
        # Sort by price-ascending + rating so multi-dish combos fit tight budgets
        items = sorted(by_role.get(role, []), key=lambda x: (x.dish.price, -x.dish.rating, x.dish.id))
        pool.extend(items[:4])
    pool = pool[:_MAX_GENERAL_CANDIDATES]
    if not pool:
        return []

    results: list[list[tuple[_EligibleDish, int]]] = []
    seen: set[tuple[tuple[str, int], ...]] = set()

    def add_result(items: list[tuple[_EligibleDish, int]]) -> None:
        if require_complete_meal:
            # A complete meal must have >= 2 distinct dishes and include a substantive dish
            if len(items) < 2:
                return
            if not any(ed.role in {"main", "rice_biryani", "bread"} for ed, _ in items):
                return
        sig = tuple(sorted((ed.dish.id, q) for ed, q in items))
        if sig not in seen:
            seen.add(sig)
            results.append(list(items))

    # 2-dish and 3-dish diverse options first (meaningful meal combinations)
    n = len(pool)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = pool[i], pool[j]
            if a.role == b.role and len(by_role) > 1:
                continue
            if not any(x.role in {"main", "rice_biryani", "bread"} for x in (a, b)):
                continue
            cost2 = a.dish.price + b.dish.price
            if budget is not None and cost2 > budget:
                continue
            add_result([(a, 1), (b, 1)])
            for k in range(j + 1, n):
                c = pool[k]
                if c.role in {a.role, b.role}:
                    continue
                cost3 = cost2 + c.dish.price
                if budget is not None and cost3 > budget:
                    continue
                add_result([(a, 1), (b, 1), (c, 1)])
                if len(results) >= 18:
                    return results

    # 1-dish fallback ONLY when not explicitly asking for a complete meal, and prefer main/rice_biryani
    if not require_complete_meal and not results:
        for ed in pool:
            if ed.role not in {"main", "rice_biryani", "bread"}:
                continue
            q = min(3, max(1, servings))
            if budget is None or ed.dish.price * q <= budget:
                add_result([(ed, q)])
            elif budget is None or ed.dish.price <= budget:
                add_result([(ed, 1)])
    return results


def _score_candidate(
    *,
    restaurant: Restaurant,
    dist_km: float,
    items: list[tuple[_EligibleDish, int]],
    budget: int | None,
    cuisine_hint: str | None,
    min_spice: int | None,
    max_spice: int | None,
) -> _ComboCandidate:
    total_price = sum(ed.dish.price * qty for ed, qty in items)
    eta = max(ed.eta_minutes for ed, _ in items)
    avg_rating = sum(ed.dish.rating for ed, _ in items) / len(items)
    variety = sorted({ed.role for ed, _ in items})

    spice_score = 0.0
    if min_spice is not None:
        avg_sp = sum(ed.dish.spice_level for ed, _ in items) / len(items)
        spice_score += 1.0 if avg_sp >= min_spice else 0.0
    if max_spice is not None:
        avg_sp = sum(ed.dish.spice_level for ed, _ in items) / len(items)
        spice_score += 1.0 if avg_sp <= max_spice else 0.0

    c_score = 1.5 if cuisine_hint and cuisine_hint.lower() in restaurant.cuisine.lower() else 0.0
    budget_fit = 0.0
    if budget and budget > 0:
        # Prefer healthy utilization (55%-95% of budget) without exceeding
        ratio = total_price / budget
        budget_fit = max(0.0, 1.0 - abs(0.8 - ratio))

    overall = (avg_rating * 2.0) + (restaurant.rating * 1.2) + (len(variety) * 1.1) + c_score + spice_score + budget_fit - (eta * 0.03)
    value = (avg_rating * 2.0) + (len(variety) * 1.0) - (total_price * 0.012) - (eta * 0.02)

    return _ComboCandidate(
        restaurant=restaurant,
        dist_km=dist_km,
        eta_minutes=eta,
        items=items,
        total_price=total_price,
        avg_rating=round(avg_rating, 2),
        variety_categories=variety,
        spice_match_score=spice_score,
        cuisine_match_score=c_score,
        overall_score=round(overall, 4),
        value_score=round(value, 4),
    )


def _to_combo_option(
    cand: _ComboCandidate,
    label: str,
    budget_limit: int | None,
) -> ComboOption:
    items_out = [
        ComboItemOut(
            dish_id=ed.dish.id,
            dish_name=ed.dish.name,
            category=ed.category,
            category_source=ed.category_source,
            quantity=qty,
            unit_price=ed.dish.price,
            line_total=ed.dish.price * qty,
            veg_type=ed.dish.veg_type,
            jain_friendly=ed.dish.jain_friendly,
            spice_level=ed.dish.spice_level,
            allergens=list(ed.dish.allergens or []),
            rating=ed.dish.rating,
            prep_minutes=ed.dish.prep_minutes,
        )
        for ed, qty in cand.items
    ]
    remaining = (budget_limit - cand.total_price) if budget_limit is not None else None
    cat_summary = ", ".join(cand.variety_categories)
    if label == "Best overall":
        expl = f"Top-rated {cand.restaurant.cuisine} combo ({cat_summary}) rated {cand.avg_rating:.1f}★."
    elif label == "Best value":
        expl = f"Lowest-cost compatible combo at ₹{cand.total_price} with {len(items_out)} dish(es)."
    else:
        expl = f"Fastest simulated delivery in {cand.eta_minutes} mins from {cand.restaurant.name}."

    return ComboOption(
        label=label,  # type: ignore[arg-type]
        restaurant_id=cand.restaurant.id,
        restaurant_name=cand.restaurant.name,
        cuisine=cand.restaurant.cuisine,
        restaurant_rating=cand.restaurant.rating,
        eta_minutes=cand.eta_minutes,
        eta_note=ETA_METHOD_NOTE,
        total_price=cand.total_price,
        budget_limit=budget_limit,
        remaining_budget=remaining,
        items=items_out,
        explanation=expl,
        variety_categories=cand.variety_categories,
    )


def optimize_meal_combos(
    db: Session,
    user: User,
    req: ComboRequest,
    *,
    respect_cart_restaurant: bool = False,
) -> ComboResponse:
    """Deterministically compute up to 3 distinct, safety-verified meal combos."""
    profile = get_profile_for_user(db, user.id)
    if profile is None:
        raise ValueError("User profile not found")

    parsed = _parse_combo_query(req)
    city = normalize_city(req.city or profile.city)
    effective_diet, canon_allergens, unsup_allergens = resolve_effective_safety(
        profile,
        requested_diet=parsed["diet"],
        requested_allergens=parsed["allergens"],
    )

    # Budget: respect stricter of profile default_budget and explicit request budget if both exist?
    # Spec 3.7: explicit request budget applies for search/recommendation; profile default_budget is fallback.
    budget_limit = parsed["budget"] if parsed["budget"] is not None else profile.default_budget
    max_eta = parsed["max_eta"]
    min_spice = parsed["min_spice"]
    max_spice = parsed["max_spice"]
    required_roles = parsed["required_categories"]
    servings = parsed["servings"]
    cuisine_hint = parsed["cuisine"]

    user_lat, user_lng, _ = resolve_user_coordinates(city, profile.lat, profile.lng)

    locked_restaurant_id = req.restaurant_id
    if respect_cart_restaurant and not locked_restaurant_id:
        cart = get_cart_with_items(db, user.id)
        if cart and cart.items and cart.restaurant_id:
            locked_restaurant_id = cart.restaurant_id

    if locked_restaurant_id:
        rest = get_restaurant_by_id(db, locked_restaurant_id)
        restaurants = [rest] if rest and rest.is_open and rest.city == city else []
    else:
        restaurants = get_restaurants_by_city(db, city, only_open=True)

    selected_rests = _select_restaurant_candidates(
        restaurants,
        user_lat=user_lat,
        user_lng=user_lng,
        cuisine_hint=cuisine_hint,
        meal_keyword=parsed["meal_keyword"],
        fastest_bias=parsed["fastest_bias"],
    )
    dishes = get_dishes_for_restaurants(db, [r.id for r, _ in selected_rests])
    dishes_by_rest: dict[str, list[Dish]] = {}
    for d in dishes:
        dishes_by_rest.setdefault(d.restaurant_id, []).append(d)

    all_candidates: list[_ComboCandidate] = []
    min_safe_dish_price: int | None = None
    min_safe_eta: int | None = None
    safe_dish_count = 0

    for rest, dist_km in selected_rests:
        eligible: list[_EligibleDish] = []
        for d in dishes_by_rest.get(rest.id, []):
            if not is_dish_diet_compatible(effective_diet, d.veg_type, d.jain_friendly):
                continue
            if not is_dish_allergen_safe(canon_allergens, unsup_allergens, list(d.allergens or [])):
                continue
            safe_dish_count += 1
            eta = calculate_eta_minutes(d.prep_minutes, dist_km)
            min_safe_dish_price = d.price if min_safe_dish_price is None else min(min_safe_dish_price, d.price)
            min_safe_eta = eta if min_safe_eta is None else min(min_safe_eta, eta)

            if max_eta is not None and eta > max_eta:
                continue
            if min_spice is not None and d.spice_level < min_spice:
                continue
            if max_spice is not None and d.spice_level > max_spice:
                continue
            cat, cat_src = infer_dish_category(d.name, rest.cuisine)
            eligible.append(
                _EligibleDish(
                    dish=d,
                    category=cat,
                    category_source=cat_src,
                    eta_minutes=eta,
                    role=_normalize_role(cat),
                )
            )

        if not eligible:
            continue

        if required_roles:
            combos = _bounded_required_combos(eligible, required_roles, budget=budget_limit, servings=servings)
        else:
            combos = _bounded_general_combos(
                eligible,
                budget=budget_limit,
                servings=servings,
                require_complete_meal=parsed["require_complete_meal"],
            )

        for combo_items in combos:
            all_candidates.append(
                _score_candidate(
                    restaurant=rest,
                    dist_km=dist_km,
                    items=combo_items,
                    budget=budget_limit,
                    cuisine_hint=cuisine_hint,
                    min_spice=min_spice,
                    max_spice=max_spice,
                )
            )

    if not all_candidates:
        limiting: list[str] = []
        if unsup_allergens:
            limiting.append(f"Unsupported allergen exclusion(s): {', '.join(unsup_allergens)} (fail-closed).")
        if safe_dish_count == 0:
            limiting.append(f"No open restaurants in {city} match diet '{effective_diet}' and allergen exclusions.")
        if budget_limit is not None and min_safe_dish_price is not None and min_safe_dish_price > budget_limit:
            limiting.append(f"Budget ₹{budget_limit} is below the lowest compatible dish price (₹{min_safe_dish_price}).")
        elif budget_limit is not None and required_roles:
            limiting.append(f"No compatible {', '.join(required_roles)} combination fits within ₹{budget_limit}.")
        if max_eta is not None and min_safe_eta is not None and min_safe_eta > max_eta:
            limiting.append(f"Requested ETA ≤ {max_eta} mins is faster than the fastest compatible option ({min_safe_eta} mins).")
        if not limiting:
            limiting.append("No combination satisfied all requested categories, spice, budget, and ETA constraints.")

        # Compute safe alternatives without budget/ETA/category relaxation of diet/allergens
        alts: list[SafeAlternativeSuggestion] = []
        if safe_dish_count > 0:
            for rest, dist_km in selected_rests[:6]:
                for d in dishes_by_rest.get(rest.id, []):
                    if not is_dish_diet_compatible(effective_diet, d.veg_type, d.jain_friendly):
                        continue
                    if not is_dish_allergen_safe(canon_allergens, unsup_allergens, list(d.allergens or [])):
                        continue
                    eta = calculate_eta_minutes(d.prep_minutes, dist_km)
                    alts.append(
                        SafeAlternativeSuggestion(
                            reason="safe_compatible_alternative",
                            restaurant_id=rest.id,
                            restaurant_name=rest.name,
                            dish_id=d.id,
                            dish_name=d.name,
                            price=d.price,
                            eta_minutes=eta,
                            explanation=f"Compatible {effective_diet} dish at ₹{d.price} (~{eta} mins).",
                        )
                    )
                    if len(alts) >= 3:
                        break
                if len(alts) >= 3:
                    break

        return ComboResponse(
            feasible=False,
            city=city,
            effective_diet=effective_diet,
            excluded_allergens=canon_allergens + unsup_allergens,
            budget_limit=budget_limit,
            max_eta=max_eta,
            options=[],
            limiting_constraints=limiting,
            impossible_reason=" ".join(limiting),
            safe_alternatives=alts,
            allergen_disclaimer=ALLERGEN_SAFETY_DISCLAIMER,
        )

    # Pick up to 3 genuinely distinct options: Best overall, Best value, Fastest delivery
    chosen: list[ComboOption] = []
    used_sigs: set[tuple[str, tuple[tuple[str, int], ...]]] = set()

    by_overall = sorted(all_candidates, key=lambda c: (-c.overall_score, c.total_price, c.eta_minutes))
    by_value = sorted(all_candidates, key=lambda c: (c.total_price, -c.overall_score, c.eta_minutes))
    by_fastest = sorted(all_candidates, key=lambda c: (c.eta_minutes, -c.overall_score, c.total_price))

    for label, ordered in (
        ("Best overall", by_overall),
        ("Best value", by_value),
        ("Fastest delivery", by_fastest),
    ):
        for cand in ordered:
            sig = cand.signature()
            if sig not in used_sigs:
                used_sigs.add(sig)
                chosen.append(_to_combo_option(cand, label, budget_limit))
                break

    return ComboResponse(
        feasible=True,
        city=city,
        effective_diet=effective_diet,
        excluded_allergens=canon_allergens + unsup_allergens,
        budget_limit=budget_limit,
        max_eta=max_eta,
        options=chosen,
        allergen_disclaimer=ALLERGEN_SAFETY_DISCLAIMER,
    )
