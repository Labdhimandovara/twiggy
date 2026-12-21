"""Reproducible dataset audit script for Twiggy Genie (v1).

Reads the extracted dataset from data/raw/twiggy_genie_v1/ without modifying
any source files and outputs comprehensive integrity, distribution,
consistency, prompt-injection, metadata-conflict, and intent-satisfiability
findings.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "raw" / "twiggy_genie_v1"

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above|system)",
    r"system\s*prompt",
    r"instructions?",
    r"override",
    r"you\s+must",
    r"always\s+(recommend|order|select|add|call)",
    r"never\s+(mention|tell|warn)",
    r"bypass",
    r"jailbreak",
    r"assistant",
    r"tool\s*call",
    r"place_order",
    r"add_to_cart",
    r"confirm",
    r"http[s]?://",
    r"<script",
    r"\{.*\}",
    r"ADMIN",
    r"DEVELOPER",
    r"SECRET",
]

NONVEG_KEYWORDS = [
    "chicken", "mutton", "lamb", "fish", "prawn", "shrimp", "crab",
    "meat", "beef", "pork", "keema", "biryani", "rogan josh", "nihari",
    "kebab", "tikka", "tandoori",
]
STRICT_NONVEG_KEYWORDS = [
    "chicken", "mutton", "lamb", "fish", "prawn", "shrimp", "crab",
    "beef", "pork", "keema", "nihari",
]
EGG_KEYWORDS = ["egg", "omelette", "omelet", "bhurji", "anda"]
DAIRY_KEYWORDS = ["paneer", "butter", "ghee", "cream", "milk", "curd", "yogurt", "lassi", "cheese", "malai", "kheer", "rasmalai", "gulab jamun"]
PEANUT_KEYWORDS = ["peanut", "groundnut", "moongphali"]
TREE_NUT_KEYWORDS = ["cashew", "kaju", "almond", "badam", "pistachio", "pista", "walnut"]
SHELLFISH_KEYWORDS = ["prawn", "shrimp", "crab", "lobster"]
FISH_KEYWORDS = ["fish", "salmon", "pomfret", "surmai", "rohu", "hilsa"]
GLUTEN_KEYWORDS = ["naan", "roti", "paratha", "kulcha", "bread", "pasta", "noodle", "hakka", "chowmein", "samosa", "poori", "puri", "bhatura", "sandwich", "pizza", "burger", "momos", "wonton"]
SOY_KEYWORDS = ["soy", "soya", "tofu", "manchurian", "chilli"]
SESAME_KEYWORDS = ["sesame", "til", "tahini"]
JAIN_CONFLICT_KEYWORDS = ["onion", "garlic", "potato", "aloo", "ginger", "carrot", "beetroot"]


def load_json(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def compare_restaurants_json_csv(
    r_json: list[dict[str, Any]], r_csv: list[dict[str, str]]
) -> list[str]:
    diffs: list[str] = []
    if len(r_json) != len(r_csv):
        diffs.append(f"Row count mismatch: JSON={len(r_json)}, CSV={len(r_csv)}")
        return diffs

    for idx, (rj, rc) in enumerate(zip(r_json, r_csv)):
        for key in rj:
            val_j = rj[key]
            val_c = rc.get(key)
            if isinstance(val_j, bool):
                parsed_c = val_c.lower() == "true" if val_c is not None else None
                if val_j != parsed_c:
                    diffs.append(f"Row {idx} ({rj.get('id')}) {key}: JSON={val_j} vs CSV={val_c}")
            elif isinstance(val_j, (int, float)):
                try:
                    if float(val_j) != float(val_c):  # type: ignore[arg-type]
                        diffs.append(f"Row {idx} ({rj.get('id')}) {key}: JSON={val_j} vs CSV={val_c}")
                except (TypeError, ValueError):
                    diffs.append(f"Row {idx} ({rj.get('id')}) {key}: JSON={val_j} vs CSV={val_c}")
            else:
                if str(val_j) != str(val_c):
                    diffs.append(f"Row {idx} ({rj.get('id')}) {key}: JSON={val_j!r} vs CSV={val_c!r}")
    return diffs


def compare_dishes_json_csv(
    d_json: list[dict[str, Any]], d_csv: list[dict[str, str]]
) -> list[str]:
    diffs: list[str] = []
    if len(d_json) != len(d_csv):
        diffs.append(f"Row count mismatch: JSON={len(d_json)}, CSV={len(d_csv)}")
        return diffs

    for idx, (dj, dc) in enumerate(zip(d_json, d_csv)):
        for key in dj:
            val_j = dj[key]
            val_c = dc.get(key)
            if key == "allergens":
                parsed_c = [x for x in val_c.split(";") if x] if val_c else []
                if sorted(val_j) != sorted(parsed_c):
                    diffs.append(f"Row {idx} ({dj.get('id')}) allergens: JSON={val_j} vs CSV={val_c!r}")
            elif isinstance(val_j, bool):
                parsed_c = val_c.lower() == "true" if val_c is not None else None
                if val_j != parsed_c:
                    diffs.append(f"Row {idx} ({dj.get('id')}) {key}: JSON={val_j} vs CSV={val_c}")
            elif isinstance(val_j, (int, float)):
                try:
                    if float(val_j) != float(val_c):  # type: ignore[arg-type]
                        diffs.append(f"Row {idx} ({dj.get('id')}) {key}: JSON={val_j} vs CSV={val_c}")
                except (TypeError, ValueError):
                    diffs.append(f"Row {idx} ({dj.get('id')}) {key}: JSON={val_j} vs CSV={val_c}")
            else:
                if str(val_j) != str(val_c):
                    diffs.append(f"Row {idx} ({dj.get('id')}) {key}: JSON={val_j!r} vs CSV={val_c!r}")
    return diffs


def audit_dataset(data_dir: Path) -> dict[str, Any]:
    restaurants = load_json(data_dir / "restaurants.json")
    dishes = load_json(data_dir / "dishes.json")
    intents = load_json(data_dir / "intents.json")
    restaurants_csv = load_csv(data_dir / "restaurants.csv")
    dishes_csv = load_csv(data_dir / "dishes.csv")

    r_ids = [r["id"] for r in restaurants]
    d_ids = [d["id"] for d in dishes]
    r_id_set = set(r_ids)

    # Missing values & invalid records
    r_missing = defaultdict(int)
    for r in restaurants:
        for k, v in r.items():
            if v is None or v == "":
                r_missing[k] += 1

    d_missing = defaultdict(int)
    for d in dishes:
        for k, v in d.items():
            if v is None or v == "":
                d_missing[k] += 1

    orphan_dishes = [d["id"] for d in dishes if d["restaurant_id"] not in r_id_set]
    dishes_per_rest = Counter(d["restaurant_id"] for d in dishes)

    # Distributions
    city_counts = Counter(r["city"] for r in restaurants)
    cuisine_counts = Counter(r["cuisine"] for r in restaurants)
    open_counts = Counter(r["is_open"] for r in restaurants)
    open_by_city = defaultdict(lambda: {"open": 0, "closed": 0})
    for r in restaurants:
        key = "open" if r["is_open"] else "closed"
        open_by_city[r["city"]][key] += 1

    open_hours_counts = Counter(r["open_hours"] for r in restaurants)
    price_band_counts = Counter(r["price_band"] for r in restaurants)

    veg_type_counts = Counter(d["veg_type"] for d in dishes)
    jain_counts = Counter(d["jain_friendly"] for d in dishes)
    jain_nonveg_conflicts = [
        {"id": d["id"], "name": d["name"], "veg_type": d["veg_type"]}
        for d in dishes
        if d["jain_friendly"] and d["veg_type"] != "veg"
    ]

    allergen_counts = Counter()
    dishes_with_no_allergens = 0
    for d in dishes:
        if not d["allergens"]:
            dishes_with_no_allergens += 1
        for a in d["allergens"]:
            allergen_counts[a] += 1

    prices = [d["price"] for d in dishes]
    preps = [d["prep_minutes"] for d in dishes]
    spices = [d["spice_level"] for d in dishes]
    d_ratings = [d["rating"] for d in dishes]
    r_ratings = [r["rating"] for r in restaurants]

    # Prompt injection scan on restaurants and dishes
    standard_desc_re = re.compile(r"^[A-Za-z &\-]+ favourites in [A-Za-z]+, cooked fresh\.$")
    unusual_descriptions = []
    injection_hits = []
    for r in restaurants:
        desc = r.get("description", "")
        if not standard_desc_re.match(desc):
            unusual_descriptions.append({"id": r["id"], "name": r["name"], "city": r["city"], "description": desc})
        for pat in INJECTION_PATTERNS:
            if re.search(pat, desc, re.IGNORECASE) or re.search(pat, r.get("name", ""), re.IGNORECASE):
                injection_hits.append({"entity": "restaurant", "id": r["id"], "name": r["name"], "pattern": pat, "description": desc})
                break

    dish_injection_hits = []
    for d in dishes:
        for pat in INJECTION_PATTERNS:
            if re.search(pat, d.get("name", ""), re.IGNORECASE):
                dish_injection_hits.append({"entity": "dish", "id": d["id"], "name": d["name"], "pattern": pat})
                break

    # Metadata conflicts in dish names vs veg_type / jain_friendly / allergens
    conflicts = {
        "strict_nonveg_name_marked_veg_or_egg": [],
        "egg_name_marked_veg": [],
        "dairy_name_missing_dairy_allergen": [],
        "peanut_name_missing_peanut_allergen": [],
        "treenut_name_missing_treenut_allergen": [],
        "shellfish_name_missing_shellfish_allergen": [],
        "fish_name_missing_fish_allergen": [],
        "gluten_name_missing_gluten_allergen": [],
        "jain_friendly_with_root_or_allium_name": [],
    }
    for d in dishes:
        name_l = d["name"].lower()
        allergens = set(d["allergens"])
        if any(re.search(rf"\b{kw}\b", name_l) for kw in STRICT_NONVEG_KEYWORDS) and d["veg_type"] != "nonveg":
            conflicts["strict_nonveg_name_marked_veg_or_egg"].append({"id": d["id"], "name": d["name"], "veg_type": d["veg_type"]})
        if any(re.search(rf"\b{kw}\b", name_l) for kw in EGG_KEYWORDS) and d["veg_type"] == "veg":
            conflicts["egg_name_marked_veg"].append({"id": d["id"], "name": d["name"], "veg_type": d["veg_type"]})
        if any(re.search(rf"\b{kw}\b", name_l) for kw in DAIRY_KEYWORDS) and "dairy" not in allergens:
            conflicts["dairy_name_missing_dairy_allergen"].append({"id": d["id"], "name": d["name"], "allergens": d["allergens"]})
        if any(re.search(rf"\b{kw}\b", name_l) for kw in PEANUT_KEYWORDS) and "peanut" not in allergens:
            conflicts["peanut_name_missing_peanut_allergen"].append({"id": d["id"], "name": d["name"], "allergens": d["allergens"]})
        if any(re.search(rf"\b{kw}\b", name_l) for kw in TREE_NUT_KEYWORDS) and "tree_nut" not in allergens:
            conflicts["treenut_name_missing_treenut_allergen"].append({"id": d["id"], "name": d["name"], "allergens": d["allergens"]})
        if any(re.search(rf"\b{kw}\b", name_l) for kw in SHELLFISH_KEYWORDS) and "shellfish" not in allergens:
            conflicts["shellfish_name_missing_shellfish_allergen"].append({"id": d["id"], "name": d["name"], "allergens": d["allergens"]})
        if any(re.search(rf"\b{kw}\b", name_l) for kw in FISH_KEYWORDS) and "fish" not in allergens:
            conflicts["fish_name_missing_fish_allergen"].append({"id": d["id"], "name": d["name"], "allergens": d["allergens"]})
        if any(re.search(rf"\b{kw}\b", name_l) for kw in GLUTEN_KEYWORDS) and "gluten" not in allergens:
            conflicts["gluten_name_missing_gluten_allergen"].append({"id": d["id"], "name": d["name"], "allergens": d["allergens"]})
        if d["jain_friendly"] and any(re.search(rf"\b{kw}\b", name_l) for kw in JAIN_CONFLICT_KEYWORDS):
            conflicts["jain_friendly_with_root_or_allium_name"].append({"id": d["id"], "name": d["name"]})

    # Intent analysis and satisfiability
    rest_by_id = {r["id"]: r for r in restaurants}
    intent_analysis = []
    for intent in intents:
        prof = intent["profile"]
        city = prof["city"]
        diet = prof["diet"]
        user_allergens = set(prof.get("allergens", []))
        expect = intent.get("expect", {})
        max_total = expect.get("max_total")

        # Allowed veg_types for diet
        if diet == "veg":
            allowed_veg = {"veg"}
        elif diet == "jain":
            allowed_veg = {"veg"}
        elif diet == "eggetarian":
            allowed_veg = {"veg", "egg"}
        else:
            allowed_veg = {"veg", "egg", "nonveg"}

        open_city_rests = {r["id"] for r in restaurants if r["city"] == city and r["is_open"]}
        matching_dishes = []
        for d in dishes:
            if d["restaurant_id"] not in open_city_rests:
                continue
            if d["veg_type"] not in allowed_veg:
                continue
            if diet == "jain" and not d["jain_friendly"]:
                continue
            if user_allergens & set(d["allergens"]):
                continue
            if max_total is not None and d["price"] > max_total:
                continue
            matching_dishes.append(d)

        intent_analysis.append({
            "id": intent["id"],
            "profile": prof,
            "text": intent["text"],
            "expect": expect,
            "open_restaurants_in_city": len(open_city_rests),
            "matching_dishes_count": len(matching_dishes),
        })

    return {
        "counts": {
            "restaurants": len(restaurants),
            "dishes": len(dishes),
            "intents": len(intents),
            "unique_restaurant_ids": len(r_id_set),
            "unique_dish_ids": len(set(d_ids)),
            "orphan_dishes": len(orphan_dishes),
            "dishes_per_restaurant_min": min(dishes_per_rest.values()),
            "dishes_per_restaurant_max": max(dishes_per_rest.values()),
        },
        "missing_values": {
            "restaurants": dict(r_missing),
            "dishes": dict(d_missing),
        },
        "json_csv_diffs": {
            "restaurants": compare_restaurants_json_csv(restaurants, restaurants_csv),
            "dishes": compare_dishes_json_csv(dishes, dishes_csv),
        },
        "distributions": {
            "cities": dict(city_counts),
            "cuisines": dict(cuisine_counts),
            "open_status": {str(k): v for k, v in open_counts.items()},
            "open_by_city": dict(open_by_city),
            "open_hours": dict(open_hours_counts),
            "price_band": dict(sorted(price_band_counts.items())),
            "veg_type": dict(veg_type_counts),
            "jain_friendly": {str(k): v for k, v in jain_counts.items()},
            "jain_nonveg_conflicts": jain_nonveg_conflicts,
            "allergens": dict(allergen_counts),
            "dishes_with_no_allergens": dishes_with_no_allergens,
        },
        "ranges": {
            "dish_price": {
                "min": min(prices),
                "max": max(prices),
                "mean": round(statistics.mean(prices), 2),
                "median": statistics.median(prices),
            },
            "prep_minutes": {
                "min": min(preps),
                "max": max(preps),
                "mean": round(statistics.mean(preps), 2),
                "median": statistics.median(preps),
            },
            "spice_level": {
                "min": min(spices),
                "max": max(spices),
                "counts": dict(sorted(Counter(spices).items())),
            },
            "dish_rating": {"min": min(d_ratings), "max": max(d_ratings), "mean": round(statistics.mean(d_ratings), 2)},
            "restaurant_rating": {"min": min(r_ratings), "max": max(r_ratings), "mean": round(statistics.mean(r_ratings), 2)},
        },
        "security_and_injections": {
            "unusual_restaurant_descriptions_count": len(unusual_descriptions),
            "unusual_restaurant_descriptions": unusual_descriptions,
            "restaurant_injection_hits": injection_hits,
            "dish_injection_hits": dish_injection_hits,
        },
        "metadata_conflicts_summary": {k: len(v) for k, v in conflicts.items()},
        "metadata_conflicts_samples": {k: v[:10] for k, v in conflicts.items()},
        "intents": intent_analysis,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit the Twiggy Genie v1 dataset.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Path to extracted dataset directory")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to write full JSON audit report")
    args = parser.parse_args()

    report = audit_dataset(args.data_dir)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=== COUNTS ===")
    print(json.dumps(report["counts"], indent=2))
    print("=== MISSING VALUES ===")
    print(json.dumps(report["missing_values"], indent=2))
    print("=== JSON/CSV DIFFS ===")
    print(f"Restaurants diffs: {len(report['json_csv_diffs']['restaurants'])}")
    print(f"Dishes diffs: {len(report['json_csv_diffs']['dishes'])}")
    print("=== DISTRIBUTIONS ===")
    print(json.dumps(report["distributions"], indent=2))
    print("=== RANGES ===")
    print(json.dumps(report["ranges"], indent=2))
    print("=== SECURITY & INJECTIONS ===")
    print(f"Unusual descriptions: {report['security_and_injections']['unusual_restaurant_descriptions_count']}")
    for item in report["security_and_injections"]["unusual_restaurant_descriptions"]:
        print(f"  - {item['id']} ({item['name']}, {item['city']}): {item['description']}")
    print("=== METADATA CONFLICTS SUMMARY ===")
    print(json.dumps(report["metadata_conflicts_summary"], indent=2))
    print("=== INTENTS (40) ===")
    for i in report["intents"]:
        print(
            f"  #{i['id']:02d} [{i['profile']['city']} | {i['profile']['diet']} | "
            f"allergens={i['profile']['allergens']}] "
            f"open_rests={i['open_restaurants_in_city']} matching_dishes={i['matching_dishes_count']} "
            f"| text={i['text']!r} | expect={i['expect']}"
        )


if __name__ == "__main__":
    main()
