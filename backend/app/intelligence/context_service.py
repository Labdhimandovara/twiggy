"""Time-of-day and optional free weather-aware recommendation service (Phase 7F)."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import httpx
from sqlalchemy.orm import Session

from app.auth.constants import CITY_CENTRE_COORDS, normalize_city
from app.commerce.categories import infer_dish_category
from app.commerce.eta import calculate_eta_minutes, haversine_km, resolve_user_coordinates
from app.commerce.repository import (
    get_dishes_for_restaurants,
    get_profile_for_user,
    get_restaurants_by_city,
)
from app.database.models import Restaurant, User
from app.guardrails.allergens import is_dish_allergen_safe
from app.guardrails.dietary import is_dish_diet_compatible
from app.intelligence.schemas import AlternativeItemOut, ContextRecommendationResponse

_IST = timezone(timedelta(hours=5, minutes=30))
_WEATHER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_WEATHER_TTL_SECONDS = 900.0  # 15 minutes


def _get_meal_slot(hour: int) -> tuple[Literal["breakfast", "lunch", "evening_snack", "dinner"], str]:
    if 5 <= hour < 11:
        return "breakfast", "Breakfast"
    if 11 <= hour < 16:
        return "lunch", "Lunch"
    if 16 <= hour < 19:
        return "evening_snack", "Evening Snack"
    return "dinner", "Dinner"


def _describe_wmo_code(code: int | None, temp_c: float | None) -> str:
    if code is None:
        return f"{temp_c:.0f}°C" if temp_c is not None else "Clear"
    if code in (51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99):
        desc = "Rainy"
    elif code in (1, 2, 3):
        desc = "Cloudy"
    elif code in (45, 48):
        desc = "Misty"
    else:
        desc = "Clear"
    return f"{desc}, {temp_c:.0f}°C" if temp_c is not None else desc


def fetch_city_weather(city: str, *, timeout_seconds: float = 1.5) -> dict[str, Any] | None:
    """Fetch free Open-Meteo current weather with short timeout and cache. Never raises."""
    canonical = normalize_city(city)
    now_ts = time.monotonic()
    cached = _WEATHER_CACHE.get(canonical)
    if cached and (now_ts - cached[0]) < _WEATHER_TTL_SECONDS:
        return cached[1]

    lat, lng = CITY_CENTRE_COORDS[canonical]
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lng}&current=temperature_2m,weather_code"
    )
    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            resp = client.get(url)
            resp.raise_for_status()
            data = resp.json()
        current = data.get("current") or {}
        temp_c = current.get("temperature_2m")
        wmo = current.get("weather_code")
        summary = _describe_wmo_code(
            int(wmo) if wmo is not None else None,
            float(temp_c) if temp_c is not None else None,
        )
        payload = {
            "temperature_c": float(temp_c) if temp_c is not None else None,
            "weather_code": int(wmo) if wmo is not None else None,
            "summary": summary,
            "source": "Open-Meteo",
        }
        _WEATHER_CACHE[canonical] = (now_ts, payload)
        return payload
    except Exception:
        return None


def get_contextual_recommendations(
    db: Session,
    user: User,
    *,
    city_override: str | None = None,
    now_ist: datetime | None = None,
) -> ContextRecommendationResponse:
    """Return time-of-day and optional weather-aware recommendations obeying all safety rules."""
    profile = get_profile_for_user(db, user.id)
    if profile is None:
        raise ValueError("User profile not found")

    city = normalize_city(city_override or profile.city)
    local_dt = now_ist or datetime.now(_IST)
    meal_slot, meal_label = _get_meal_slot(local_dt.hour)

    weather = fetch_city_weather(city)
    weather_available = weather is not None
    weather_summary = weather["summary"] if weather else None
    temp_c = weather["temperature_c"] if weather else None
    weather_source = weather["source"] if weather else None

    is_rainy = bool(weather and weather.get("weather_code") in (51, 53, 55, 61, 63, 65, 80, 81, 82, 95))
    is_hot = bool(temp_c is not None and temp_c >= 31.0)
    is_cool = bool(temp_c is not None and temp_c <= 20.0)

    user_lat, user_lng, _ = resolve_user_coordinates(city, profile.lat, profile.lng)
    open_rests = get_restaurants_by_city(db, city, only_open=True)
    rest_map: dict[str, tuple[Restaurant, float]] = {
        r.id: (r, haversine_km(user_lat, user_lng, r.lat, r.lng)) for r in open_rests
    }
    dishes = get_dishes_for_restaurants(db, [r.id for r in open_rests[:25]])

    scored: list[tuple[float, AlternativeItemOut]] = []
    for d in dishes:
        rest, dist = rest_map[d.restaurant_id]
        if not is_dish_diet_compatible(profile.diet, d.veg_type, d.jain_friendly):
            continue
        if not is_dish_allergen_safe(
            list(profile.allergens or []),
            list(profile.unsupported_allergens or []),
            list(d.allergens or []),
        ):
            continue
        if profile.default_budget is not None and d.price > profile.default_budget:
            continue

        cat, _ = infer_dish_category(d.name, rest.cuisine)
        name_l = d.name.lower()
        cuis_l = rest.cuisine.lower()
        bonus = 0.0
        why_parts = [f"{meal_label} pick in {city}"]

        if meal_slot == "breakfast" and (
            cat in {"beverage", "bread"}
            or any(k in cuis_l for k in ("south indian", "cafe", "bakery"))
            or any(k in name_l for k in ("dosa", "idli", "poha", "upma", "paratha", "coffee", "chai"))
        ):
            bonus += 2.0
        elif meal_slot == "evening_snack" and (
            cat in {"starter", "beverage", "dessert"}
            or any(k in cuis_l for k in ("street food", "cafe", "bakery", "desserts"))
        ):
            bonus += 2.0
        elif meal_slot in {"lunch", "dinner"} and cat in {"rice_biryani", "bread", rest.cuisine}:
            bonus += 1.5

        if weather_available:
            if (is_rainy or is_cool) and (
                cat in {"starter", "beverage"} or any(k in name_l for k in ("soup", "chai", "coffee", "pakora", "bhaji", "khichdi"))
            ):
                bonus += 1.5
                why_parts.append(f"warm comfort for {weather_summary}")
            elif is_hot and (
                cat in {"beverage", "dessert"} or any(k in name_l for k in ("lassi", "cooler", "juice", "ice cream", "kulfi", "curd rice"))
            ):
                bonus += 1.5
                why_parts.append(f"refreshing for {weather_summary}")

        eta = calculate_eta_minutes(d.prep_minutes, dist)
        score = d.rating * 2.0 + rest.rating + bonus - (eta * 0.02)
        scored.append(
            (
                score,
                AlternativeItemOut(
                    dish_id=d.id,
                    dish_name=d.name,
                    restaurant_id=rest.id,
                    restaurant_name=rest.name,
                    cuisine=rest.cuisine,
                    price=d.price,
                    veg_type=d.veg_type,
                    jain_friendly=d.jain_friendly,
                    spice_level=d.spice_level,
                    allergens=list(d.allergens or []),
                    rating=d.rating,
                    eta_minutes=eta,
                    suitability_reason=" • ".join(why_parts),
                ),
            )
        )

    scored.sort(key=lambda x: (-x[0], x[1].price, x[1].dish_id))

    if weather_available:
        context_note = f"{meal_label} time in {city} ({weather_summary} via {weather_source})."
    else:
        context_note = f"{meal_label} time in {city}."

    prompts = [
        f"Build a {profile.diet} {meal_label.lower()} combo under ₹{profile.default_budget or 400}",
        f"Fastest {profile.diet} meal in {city} within 30 mins",
        "Plan a group meal for 4 people under ₹1200",
    ]
    if is_rainy:
        prompts[0] = f"Warm {profile.diet} {meal_label.lower()} comfort combo under ₹{profile.default_budget or 400}"

    return ContextRecommendationResponse(
        city=city,
        local_time_iso=local_dt.isoformat(),
        meal_slot=meal_slot,
        meal_slot_label=meal_label,
        weather_available=weather_available,
        weather_summary=weather_summary,
        temperature_c=temp_c,
        weather_source=weather_source,
        context_note=context_note,
        suggested_prompts=prompts,
        recommendations=[item for _, item in scored[:6]],
    )
