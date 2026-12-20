from datetime import datetime, timezone
from contextlib import closing
from statistics import median

from database import get_connection
from product_matching import title_matches_product, extract_storage_capacity, has_storage_capacity
from product_identifier import is_standalone_resale_item, is_primary_product_sale

MINIMUM_SALES = 3

CONDITION_FACTORS = {
    "new": 1.25,
    "like new": 1.15,
    "refurbished": 1.10,
    "used - working": 1.00,
    "used": 1.00,
    "used - complete": 1.00,
    "used - incomplete": 0.80,
    "for parts": 0.55,
    "spares or repairs": 0.55,
}


def normalise_condition(condition):
    if not condition:
        return None
    return condition.strip().lower()


def parse_sale_date(value):
    if not value:
        return None
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date
    except (ValueError, TypeError):
        return None


def remove_outliers(records):
    """Remove extreme prices using median absolute deviation."""
    if len(records) < 5:
        return records
    prices = [record["price"] for record in records]
    centre = median(prices)
    deviations = [abs(price - centre) for price in prices]
    mad = median(deviations)
    if mad == 0:
        return [record for record in records if record["price"] == centre]
    return [record for record in records if abs(record["price"] - centre) / mad <= 3.5]


def _calculate_valuation(product_id, product, sales, target_condition=None, target_capacity_gb=None):
    if not product:
        return {
            "product_id": product_id,
            "valuation_available": False,
            "reason": "Product record not found."
        }

    brand = product["brand"]
    model = product["model"]
    category = (product["category"] or "").casefold()
    matched_sales = []
    mismatched_sales = 0
    for sale in sales:
        if (
            is_standalone_resale_item(sale["title"])
            and is_primary_product_sale(sale["title"], product["category"], brand, model)
            and title_matches_product(sale["title"], brand, model)
        ):
            matched_sales.append(sale)
        else:
            mismatched_sales += 1
    sales = matched_sales

    capacity_sensitive = category in {
        "phones and tablets", "computers", "computer components", "games consoles"
    }
    if capacity_sensitive and target_capacity_gb == -1:
        return {
            "product_id": product_id,
            "valuation_available": False,
            "sales_count": 0,
            "mismatched_sales_excluded": mismatched_sales,
            "reason": "Target listing contains multiple capacity values; exact storage specification cannot be determined."
        }

    if capacity_sensitive:
        sale_capacities = [
            extract_storage_capacity(sale["title"])
            for sale in sales
        ]
        any_capacity_data = any(has_storage_capacity(sale["title"]) for sale in sales)
        if target_capacity_gb is not None:
            capacity_matched = []
            for sale, capacity in zip(sales, sale_capacities):
                if capacity == target_capacity_gb:
                    capacity_matched.append(sale)
                else:
                    mismatched_sales += 1
            sales = capacity_matched
        elif any_capacity_data:
            return {
                "product_id": product_id,
                "valuation_available": False,
                "sales_count": 0,
                "mismatched_sales_excluded": mismatched_sales,
                "reason": "Storage capacity is not explicit on the target listing; capacity-specific sold prices cannot safely be compared."
            }

    if not sales:
        return {
            "product_id": product_id,
            "valuation_available": False,
            "sales_count": 0,
            "mismatched_sales_excluded": mismatched_sales,
            "reason": "No verified completed sales match the exact product model."
        }

    target = normalise_condition(target_condition)
    target_factor = CONDITION_FACTORS.get(target)

    candidates = []

    for sale in sales:

        sale_condition = normalise_condition(
            sale["condition"]
        )

        sale_factor = CONDITION_FACTORS.get(
            sale_condition
        )

        price = float(sale["sale_price"])

        if target is None:
            adjusted_price = price
            exact = False

        elif sale_condition == target:
            adjusted_price = price
            exact = True

        elif target_factor and sale_factor:
            adjusted_price = (
                price * target_factor / sale_factor
            )
            exact = False

        else:
            continue

        candidates.append({
            "price": adjusted_price,
            "exact": exact,
            "sold_at": parse_sale_date(sale["sold_at"])
        })

    exact_candidates = [
        record for record in candidates
        if record["exact"]
    ]

    # Prefer exact-condition sales when there are
    # at least three available.

    if target and len(exact_candidates) >= MINIMUM_SALES:
        candidates = exact_candidates

    raw_count = len(candidates)

    # Remove extreme prices.
    filtered = remove_outliers(candidates)

    sales_count = len(filtered)
    outliers_removed = raw_count - sales_count

    if sales_count < MINIMUM_SALES:
        return {
            "product_id": product_id,
            "valuation_available": False,
            "sales_count": sales_count,
            "outliers_removed": outliers_removed,
            "mismatched_sales_excluded": mismatched_sales,
            "provisional_price": round(median(record["price"] for record in filtered), 2) if filtered else None,
            "provisional_adjusted_matches": sum(not record["exact"] for record in filtered),
            "reason": "Insufficient comparable sales. Minimum required: 3."
        }

    prices = [
        record["price"] for record in filtered
    ]

    exact_matches = sum(
        1 for record in filtered if record["exact"]
    )

    adjusted_matches = sales_count - exact_matches

    # Analyse sale recency.

    now = datetime.now(timezone.utc)

    dated_sales = [
        record["sold_at"]
        for record in filtered
        if record["sold_at"] is not None
    ]

    recent_sales_count = sum(
        1 for date in dated_sales
        if (now - date).days <= 90
        and (now - date).days >= 0
    )

    if not dated_sales:
        freshness = "unknown"

    else:
        latest_sale = max(dated_sales)
        age_days = max(0, (now - latest_sale).days)

        if age_days <= 90:
            freshness = "recent"
        elif age_days <= 180:
            freshness = "ageing"
        else:
            freshness = "stale"

    # Confidence calculation.
    # This is a provisional scoring model, not a
    # statistically calibrated probability.

    confidence = min(100, sales_count * 15)

    if adjusted_matches:
        confidence *= 0.75

    if exact_matches >= MINIMUM_SALES:
        confidence = min(100, confidence + 15)

    if freshness == "stale":
        confidence *= 0.75

    elif freshness == "unknown":
        confidence *= 0.85

    return {
        "product_id": product_id,
        "storage_capacity_gb": target_capacity_gb,
        "median_price": round(median(prices), 2),
        "average_price": round(sum(prices) / sales_count, 2),
        "minimum_price": round(min(prices), 2),
        "maximum_price": round(max(prices), 2),
        "sales_count": sales_count,
        "raw_sales_count": raw_count,
        "mismatched_sales_excluded": mismatched_sales,
        "outliers_removed": outliers_removed,
        "exact_matches": exact_matches,
        "adjusted_matches": adjusted_matches,
        "recent_sales_count": recent_sales_count,
        "freshness": freshness,
        "confidence_score": round(confidence, 1),
        "valuation_available": True
    }


def get_market_valuation(product_id, target_condition=None, target_capacity_gb=None):
    """Calculate a single product valuation."""
    key = (product_id, target_condition, target_capacity_gb)
    results = get_market_valuations([key])
    return results[key]


def get_market_valuations(requests, excluded_sale_ids=(), approved_sale_ids=()):
    """Calculate many product/condition valuations using one DB connection.

    requests is an iterable of (product_id, target_condition) pairs.
    """
    request_keys = list(dict.fromkeys(
        tuple(request) if len(request) == 3 else (request[0], request[1], None)
        for request in requests
    ))
    product_ids = list(dict.fromkeys(
        product_id for product_id, _, _ in request_keys if product_id is not None
    ))
    if not product_ids:
        return {}

    placeholders = ",".join("?" for _ in product_ids)
    with closing(get_connection()) as connection:
        products = connection.execute(
            f"SELECT id, brand, model, category FROM products WHERE id IN ({placeholders})",
            tuple(product_ids),
        ).fetchall()
        sales = connection.execute(
            f"""
            SELECT id, product_id, title, sale_price, condition, sold_at, verified
            FROM completed_sales
            WHERE product_id IN ({placeholders})
              AND sale_price > 0
            ORDER BY sold_at DESC
            """,
            tuple(product_ids),
        ).fetchall()

    products_by_id = {row["id"]: row for row in products}
    sales_by_id = {}
    for sale in sales:
        if sale["id"] in excluded_sale_ids or not (sale["verified"] or sale["id"] in approved_sale_ids):
            continue
        sales_by_id.setdefault(sale["product_id"], []).append(sale)

    results = {}
    for product_id, target_condition, target_capacity_gb in request_keys:
        results[(product_id, target_condition, target_capacity_gb)] = _calculate_valuation(
            product_id,
            products_by_id.get(product_id),
            sales_by_id.get(product_id, []),
            target_condition,
            target_capacity_gb,
        )
    return results
