"""Haversine distance and simulated delivery ETA engine."""

from __future__ import annotations

import math

from app.auth.constants import CITY_CENTRE_COORDS, normalize_city
from app.commerce.errors import CommerceError
from app.config import settings

EARTH_RADIUS_KM = 6371.0
ETA_METHOD_NOTE = "Simulated estimate based on Haversine distance at configurable courier speed (not live traffic)."


def validate_coordinates(lat: float, lng: float) -> tuple[float, float]:
    """Validate finite geographic coordinates."""
    if (
        not isinstance(lat, (int, float))
        or not isinstance(lng, (int, float))
        or math.isnan(lat)
        or math.isnan(lng)
        or math.isinf(lat)
        or math.isinf(lng)
        or not (-90.0 <= lat <= 90.0)
        or not (-180.0 <= lng <= 180.0)
    ):
        raise CommerceError(
            code="INVALID_COORDINATES",
            message=f"Invalid coordinates: ({lat}, {lng}).",
            status_code=422,
            details={"lat": lat, "lng": lng},
        )
    return float(lat), float(lng)


def resolve_user_coordinates(
    city: str,
    lat: float | None,
    lng: float | None,
) -> tuple[float, float, bool]:
    """Return (lat, lng, used_city_centre_fallback) for a user's city/coordinates."""
    canonical_city = normalize_city(city)
    if lat is not None and lng is not None:
        v_lat, v_lng = validate_coordinates(lat, lng)
        return v_lat, v_lng, False
    c_lat, c_lng = CITY_CENTRE_COORDS[canonical_city]
    return c_lat, c_lng, True


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two coordinates."""
    a_lat, a_lng = validate_coordinates(lat1, lng1)
    b_lat, b_lng = validate_coordinates(lat2, lng2)

    if a_lat == b_lat and a_lng == b_lng:
        return 0.0

    phi1 = math.radians(a_lat)
    phi2 = math.radians(b_lat)
    d_phi = math.radians(b_lat - a_lat)
    d_lambda = math.radians(b_lng - a_lng)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(EARTH_RADIUS_KM * c, 3)


def calculate_travel_minutes(
    distance_km: float,
    speed_kmh: float | None = None,
) -> int:
    """Compute travel time in minutes: ceil(distance_km / speed_kmh * 60)."""
    speed = speed_kmh if speed_kmh and speed_kmh > 0 else settings.default_delivery_speed_kmh
    if distance_km <= 0.0:
        return 0
    return int(math.ceil((distance_km / speed) * 60.0))


def calculate_eta_minutes(
    prep_minutes: int,
    distance_km: float,
    speed_kmh: float | None = None,
) -> int:
    """Compute simulated delivery ETA: prep_minutes + ceil(distance_km / speed * 60)."""
    return int(prep_minutes) + calculate_travel_minutes(distance_km, speed_kmh=speed_kmh)
