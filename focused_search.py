"""Default searches for identifiable products within the trial budget."""
import os
import re

from product_identifier import assess_condition
from product_matching import title_matches_product
from model_catalogue import MODELS, research_group

FOCUSED_MODELS = tuple((brand, model) for brand, model, _, _ in MODELS)
FOCUSED_TERMS = [f"{brand} {model}" if not model.lower().startswith(brand.lower() + " ")
                 else model for brand, model in FOCUSED_MODELS]


def focused_search_enabled():
    # Explicit custom search terms retain their existing behaviour.
    return not os.getenv("EBAY_SEARCH_TERMS", "").strip()


def _has_excluded_accessory_terms(title):
    if re.search(r"\b(?:lens cap|lens hood|lens filter|mount adapter|adapter ring|"
                 r"ssd enclosure|heatsink|heat sink|empty box|empty case|"
                 r"minifig(?:ure)? only|figures only|replacement|spares|"
                 r"for parts|repair|sticker sheet|instruction manual)\b", title, re.I):
        return True
    return bool(
        re.search(r"\b(?:charger|battery|batteries|case|ear pads|earpads|replacement)\b", title, re.I)
        and not re.search(
            r"\b(?:with|including|incl\.?)\s+(?:a\s+)?(?:charger|battery|batteries|case)\b",
            title,
            re.I,
        )
    )


def focused_candidate(title, identity, condition=""):
    if not identity.get("is_resale_item") or not identity.get("brand") or not identity.get("model"):
        return False
    if assess_condition(condition, title)["risk_level"] == "High":
        return False
    if _has_excluded_accessory_terms(title):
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


def review_candidate(title, identity, condition=""):
    """Keep identifiable, standalone products outside the catalogue for review."""
    return bool(
        identity.get("is_resale_item")
        and identity.get("brand")
        and identity.get("model")
        and assess_condition(condition, title)["risk_level"] != "High"
        and not _has_excluded_accessory_terms(title)
    )
