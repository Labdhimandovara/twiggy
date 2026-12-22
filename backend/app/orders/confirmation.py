"""Cryptographically secure opaque confirmation tokens and canonical snapshot hashing."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from typing import Any


def generate_confirmation_token() -> tuple[str, str]:
    """Return (opaque_token, sha256_hex_hash) using CSPRNG."""
    opaque_token = f"tg_conf_{secrets.token_urlsafe(32)}"
    return opaque_token, hash_confirmation_token(opaque_token)


def hash_confirmation_token(opaque_token: str) -> str:
    """Compute SHA-256 hex digest of an opaque confirmation ID."""
    return hashlib.sha256(opaque_token.encode("utf-8")).hexdigest()


def compute_cart_snapshot_hash(
    *,
    user_id: uuid.UUID,
    cart_id: uuid.UUID,
    cart_version: int,
    restaurant_id: str,
    items: list[tuple[str, int, int]],
    total_amount: int,
    delivery_address: str,
    city: str,
    lat: float,
    lng: float,
    diet: str,
    allergens: list[str],
    unsupported_allergens: list[str],
    effective_budget: int | None,
) -> str:
    """Compute deterministic canonical SHA-256 hash of cart, prices, location, and safety state."""
    canonical_payload: dict[str, Any] = {
        "user_id": str(user_id),
        "cart_id": str(cart_id),
        "cart_version": int(cart_version),
        "restaurant_id": restaurant_id,
        "items": [
            {"dish_id": d_id, "unit_price": int(price), "quantity": int(qty)}
            for d_id, price, qty in sorted(items, key=lambda x: x[0])
        ],
        "total_amount": int(total_amount),
        "delivery_address": delivery_address,
        "city": city,
        "lat": round(float(lat), 6),
        "lng": round(float(lng), 6),
        "diet": diet,
        "allergens": sorted(allergens),
        "unsupported_allergens": sorted(unsupported_allergens),
        "effective_budget": effective_budget,
    }
    encoded = json.dumps(canonical_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
