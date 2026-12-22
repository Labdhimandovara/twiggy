"""Conservative, documented dish category inference from dish names and cuisine.

Because dishes.json in twiggy_genie_v1 does not contain a `category` column,
this module infers coarse categories using conservative keyword rules and
explicitly distinguishes inferred metadata from source cuisine metadata.
"""

from __future__ import annotations

import re

_DESSERT_KEYWORDS = (
    "gulab jamun", "jamun", "rasmalai", "rasgulla", "kheer", "halwa", "jalebi",
    "payasam", "mysore pak", "brownie", "ice cream", "cake", "pastry", "kulfi",
    "falooda", "pudding", "mousse", "laddu", "barfi", "dessert", "sweet",
)
_STARTER_KEYWORDS = (
    "tikka", "kebab", "pakora", "bhaji", "samosa", "spring roll", "manchurian",
    "65", "fry", "chaat", "bhel", "pani puri", "vada", "momos", "soup",
    "cutlet", "crispy", "chilli", "starter", "appetizer",
)
_BEVERAGE_KEYWORDS = (
    "lassi", "chai", "tea", "coffee", "juice", "shake", "smoothie", "cooler",
    "buttermilk", "mojito", "lemonade",
)
_BREAD_KEYWORDS = ("naan", "roti", "paratha", "kulcha", "bhatura", "poori", "puri")
_RICE_BIRYANI_KEYWORDS = ("biryani", "pulao", "fried rice", "jeera rice", "khichdi", "curd rice")


def _matches_any(name_lower: str, keywords: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(kw)}\b", name_lower) for kw in keywords)


def infer_dish_category(dish_name: str, restaurant_cuisine: str) -> tuple[str, str]:
    """Return (category, category_source) conservatively without inventing facts."""
    name_l = dish_name.lower()
    if _matches_any(name_l, _DESSERT_KEYWORDS):
        return "dessert", "inferred_from_name"
    if _matches_any(name_l, _BEVERAGE_KEYWORDS):
        return "beverage", "inferred_from_name"
    if _matches_any(name_l, _STARTER_KEYWORDS):
        return "starter", "inferred_from_name"
    if _matches_any(name_l, _BREAD_KEYWORDS):
        return "bread", "inferred_from_name"
    if _matches_any(name_l, _RICE_BIRYANI_KEYWORDS):
        return "rice_biryani", "inferred_from_name"
    if restaurant_cuisine.strip().lower() == "desserts":
        return "dessert", "restaurant_cuisine"
    return restaurant_cuisine, "restaurant_cuisine"


def dish_matches_category(
    dish_name: str,
    restaurant_cuisine: str,
    veg_type: str,
    jain_friendly: bool,
    requested_category: str,
) -> bool:
    """Match requested category against inferred dish category, cuisine, or dietary tag."""
    req = requested_category.strip().lower()
    inferred_cat, _ = infer_dish_category(dish_name, restaurant_cuisine)
    req_norm = req[:-1] if req.endswith("s") and req in {"desserts", "starters", "beverages", "breads"} else req
    if inferred_cat.lower() == req or inferred_cat.lower() == req_norm:
        return True
    if restaurant_cuisine.strip().lower() == req:
        return True
    if veg_type.lower() == req:
        return True
    if req == "jain" and jain_friendly:
        return True
    return False
