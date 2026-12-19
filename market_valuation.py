from datetime import datetime, timezone
from statistics import median

from database import get_connection
from product_matching import title_matches_product


MINIMUM_SALES = 3

# Provisional condition multipliers.
# Used working is the reference value.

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
        date = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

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

    deviations = [
        abs(price - centre)
        for price in prices
    ]

    mad = median(deviations)

    if mad == 0:
        return [
            record for record in records
            if record["price"] == centre
        ]

    return [
        record for record in records
        if abs(record["price"] - centre) / mad <= 3.5
    ]


def get_market_valuation(product_id, target_condition=None):

    connection = get_connection()

    try:
        product = connection.execute(
            "SELECT brand, model FROM products WHERE id = ?",
            (product_id,)
        ).fetchone()
        sales = connection.execute(
            """
            SELECT title, sale_price, condition, sold_at
            FROM completed_sales
            WHERE product_id = ?
            AND verified = 1
            AND sale_price > 0
            ORDER BY sold_at DESC
            """,
            (product_id,)
        ).fetchall()

    finally:
        connection.close()

    if not product:
        return {
            "product_id": product_id,
            "valuation_available": False,
            "reason": "Product record not found."
        }

    brand = product["brand"]
    model = product["model"]
    matched_sales = []
    mismatched_sales = 0
    for sale in sales:
        if title_matches_product(sale["title"], brand, model):
            matched_sales.append(sale)
        else:
            mismatched_sales += 1
    sales = matched_sales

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