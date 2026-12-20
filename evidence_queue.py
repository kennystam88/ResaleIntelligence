"""Prioritise manual sold-price research without inventing sale evidence."""
from urllib.parse import urlencode


def build_evidence_queue(rows, capacity_for_title):
    groups = {}
    for row in rows:
        item, identity, valuation = row["item"], row["identity"], row["valuation"]
        if (item["is_demo"] or not item["product_id"] or not identity.get("brand")
                or not identity.get("model") or not identity.get("is_resale_item")
                or row["condition"]["risk_level"] == "High" or row["score"]["eligible"]):
            continue
        # A usable valuation with sufficient recent evidence needs no research.
        if (valuation.get("valuation_available") and valuation.get("sales_count", 0) >= 4
                and valuation.get("recent_sales_count", 0) >= 3
                and valuation.get("confidence_score", 0) >= 70):
            continue
        capacity = capacity_for_title(item["title"])
        if capacity == -1:
            continue
        key = (item["product_id"], item["condition"], capacity)
        if key not in groups:
            brand, model = identity["brand"], identity["model"]
            if model.casefold().startswith(brand.casefold() + " "):
                model = model[len(brand):].strip()
            query = " ".join(str(part) for part in (
                brand, model, f"{capacity}GB" if capacity else None
            ) if part)
            groups[key] = {
                "product_id": item["product_id"], "query": query,
                "condition": item["condition"], "storage_capacity_gb": capacity,
                "verified_sales": valuation.get("sales_count", 0),
                "recent_sales": valuation.get("recent_sales_count", 0),
                "listing_count": 0, "lowest_purchase_price": item["purchase_price"],
                "listing_url": item["listing_url"], "listing_title": item["title"],
                "sold_search_url": "https://www.ebay.co.uk/sch/i.html?" + urlencode({
                    "_nkw": query, "LH_Sold": "1", "LH_Complete": "1"}),
            }
        group = groups[key]
        group["listing_count"] += 1
        if item["purchase_price"] < group["lowest_purchase_price"]:
            group.update(lowest_purchase_price=item["purchase_price"],
                         listing_url=item["listing_url"], listing_title=item["title"])
    return sorted(groups.values(), key=lambda group: (
        -group["listing_count"], -group["recent_sales"],
        -group["verified_sales"], group["lowest_purchase_price"], group["query"]))
