"""Strict title-to-product matching for sold comparables."""
import re


# Common model-family suffixes that identify a different SKU/variant when
# they immediately follow the requested model (e.g. iPhone 14 vs 14 Pro).
_VARIANT_SUFFIXES = {
    "pro", "plus", "max", "ultra", "mini", "fe", "lite",
    "se", "promax", "fold", "flip", "air", "ti", "super", "xl", "slim", "digital", "disc",
}


def _tokens(value):
    text = str(value or "").lower()
    # Split model identifiers consistently: PlayStation5 == PlayStation 5.
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text)
    return re.findall(r"[a-z0-9]+", text)


def _find_sequence(haystack, needle):
    if not needle or len(needle) > len(haystack):
        return None
    for start in range(len(haystack) - len(needle) + 1):
        if haystack[start:start + len(needle)] == needle:
            return start
    return None


def has_storage_capacity(title):
    """Whether a title contains one or more explicit GB/TB capacity values."""
    return bool(re.search(r"(?<![a-z0-9])\d+(?:\.\d+)?\s*(?:tb|gb)\b(?!\s*ram\b)", str(title or "").lower()))


def extract_storage_capacity(title):
    """Return storage capacity in GB only when exactly one value is stated."""
    matches = re.findall(r"(?<![a-z0-9])(\d+(?:\.\d+)?)\s*(tb|gb)\b(?!\s*ram\b)", str(title or "").lower())
    capacities = {
        int(round(float(value) * (1024 if unit == "tb" else 1)))
        for value, unit in matches
    }
    return next(iter(capacities)) if len(capacities) == 1 else None


def title_matches_product(title, brand, model):
    """Return True only when title contains brand + exact model family.

    A different named variant immediately after the model is rejected. This
    deliberately favours false negatives over mixing prices from different SKUs.
    """
    title_tokens = _tokens(title)
    brand_tokens = _tokens(brand)
    model_tokens = _tokens(model)

    if not title_tokens or not model_tokens:
        return False
    if brand_tokens and _find_sequence(title_tokens, brand_tokens) is None:
        family = {("apple",): "iphone", ("samsung",): "galaxy", ("sony",): "playstation"}.get(tuple(brand_tokens))
        if not family or not model_tokens or model_tokens[0] != family or family not in title_tokens:
            return False
        from product_identifier import BRANDS
        if any(_find_sequence(title_tokens, _tokens(other)) is not None for other in BRANDS
               if _tokens(other) != brand_tokens):
            return False

    # Some legacy product records store the brand twice, e.g. brand="Dyson",
    # model="Dyson V7". Remove that redundant prefix before matching.
    if brand_tokens and model_tokens[:len(brand_tokens)] == brand_tokens:
        model_tokens = model_tokens[len(brand_tokens):]
    if not model_tokens:
        return False

    model_start = _find_sequence(title_tokens, model_tokens)
    if model_start is None:
        return False

    suffix_index = model_start + len(model_tokens)
    # Storage values and colour names may appear between the base model
    # and a variant suffix (e.g. "iPhone 14 128GB Pro").
    ignored_intervening = {
        "gb", "tb", "black", "white", "blue", "red", "green",
        "purple", "gold", "silver", "midnight", "starlight",
        "space", "deep", "pink", "yellow", "ps5", "ps4", "console", "system", "bundle", "edition",
    }
    for token in title_tokens[suffix_index:suffix_index + 4]:
        if token in _VARIANT_SUFFIXES:
            return False
        if token in ignored_intervening or token.isdigit() or re.fullmatch(r"\d+(?:gb|tb)", token):
            continue
        # Stop at the first unrelated descriptor to avoid treating
        # unrelated later words as a model suffix.
        break

    return True
