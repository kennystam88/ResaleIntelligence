"""Default searches for identifiable products within the trial budget."""
import os
import re

from product_identifier import assess_condition
from product_matching import title_matches_product

FOCUSED_MODELS = (
    ("DeWalt", "DCD796"), ("DeWalt", "DCD777"),
    ("Makita", "DHP482"), ("Makita", "DTD152"), ("Makita", "DHR171"),
    ("Makita", "DGA504"), ("Dyson", "V7"), ("Dyson", "V8"), ("Dyson", "V10"),
    ("Sony", "WH-1000XM3"), ("Sony", "WH-1000XM4"),
    ("Nintendo", "Nintendo Switch Lite"),
)
FOCUSED_TERMS = [f"{brand} {model}" if not model.lower().startswith(brand.lower() + " ")
                 else model for brand, model in FOCUSED_MODELS]


def focused_search_enabled():
    # Explicit custom search terms retain their existing behaviour.
    return not os.getenv("EBAY_SEARCH_TERMS", "").strip()


def focused_candidate(title, identity, condition=""):
    if not identity.get("is_resale_item") or not identity.get("brand") or not identity.get("model"):
        return False
    if assess_condition(condition, title)["risk_level"] == "High":
        return False
    if re.search(r"\b(?:charger|battery|batteries|case|ear pads|earpads|replacement)\b", title, re.I) and not re.search(
        r"\b(?:with|including|incl\.?)\s+(?:a\s+)?(?:charger|battery|batteries|case)\b", title, re.I
    ):
        return False
    normalise = lambda value: re.sub(r"[^a-z0-9]", "", value.casefold())
    brand = identity["brand"]
    model = normalise(identity["model"])
    for maker, target in FOCUSED_MODELS:
        if maker.casefold() != brand.casefold():
            continue
        target_key = normalise(target)
        if model not in (target_key, normalise(maker) + target_key):
            continue
        return title_matches_product(title, maker, target)
    return False
