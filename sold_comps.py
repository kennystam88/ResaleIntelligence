"""Sold-comparable ingestion via SoldComps.io.

This is an optional third-party provider, not an eBay API. Calls are explicit,
admin-authenticated and limited to one product or a small capped batch.
Only GBP sales with known prices and no provider exclusion flags are stored.
"""
import hmac
import json
import os
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, Header, HTTPException, Query

from database import get_connection
from product_matching import title_matches_product, extract_storage_capacity
from product_identifier import is_standalone_resale_item, is_primary_product_sale

router = APIRouter(prefix="/api/admin/sold-comps", tags=["Sold-comparable data"])
BASE_URL = "https://www.soldcomps.io/v1/sold"


def _authorise(token):
    expected = os.getenv("RESALE_ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="Admin API is not configured.")
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Invalid admin token.")


def _request_sales(query, api_key, limit):
    params = urlencode({
        "q": query,
        "site": "EBAY_GB",
        "days": 90,
        "limit": limit,
    })
    request = Request(
        f"{BASE_URL}?{params}",
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:500]
        raise HTTPException(status_code=502, detail=f"Sold-comps provider returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise HTTPException(status_code=502, detail=f"Could not reach sold-comps provider: {error.reason}") from error
    except (ValueError, UnicodeDecodeError) as error:
        raise HTTPException(status_code=502, detail="Sold-comps provider returned invalid JSON.") from error


@router.post("/products/{product_id}/sync")
def sync_product_sales(
    product_id: int,
    limit: int = Query(default=10, ge=3, le=25),
    x_admin_token: str | None = Header(default=None),
):
    """Fetch up to 25 recent UK sold comps for one known product.

    Each successful provider call costs 20 credits plus one per sale returned.
    The free plan has 2,000 monthly credits and may have daily search caps.
    """
    _authorise(x_admin_token)
    api_key = os.getenv("SOLDCOMPS_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Configure SOLDCOMPS_API_KEY in the staging environment first.",
        )

    return _sync_product_sales(product_id, limit, api_key)


def _sync_product_sales(product_id, limit, api_key, search_query=None, target_capacity=None):

    with closing(get_connection()) as connection:
        product = connection.execute(
            "SELECT id, brand, model, category FROM products WHERE id=?",
            (product_id,),
        ).fetchone()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    brand = (product["brand"] or "").strip()
    model = (product["model"] or "").strip()
    if not brand or not model or len(model) < 2:
        raise HTTPException(
            status_code=422,
            detail="This product lacks a sufficiently specific brand and model for safe sold-comparable matching.",
        )

    query = search_query or f'"{brand}" "{model}"'
    payload = _request_sales(query, api_key, limit)
    if payload.get("site") != "EBAY_GB":
        raise HTTPException(status_code=502, detail="Provider returned an unexpected marketplace.")
    stats = payload.get("stats") or {}
    if stats.get("currency") not in (None, "GBP"):
        raise HTTPException(status_code=502, detail="Provider returned non-GBP valuation data.")

    imported = 0
    skipped = 0
    skip_reasons = Counter()
    with closing(get_connection()) as connection:
        for sale in payload.get("items") or []:
            flags = sale.get("flags") or []
            sold_price = sale.get("sold_price") or {}
            shipping = sale.get("shipping") or {}
            url = str(sale.get("url") or "").strip()
            sale_id = str(sale.get("item_id") or "").strip()
            sold_date = str(sale.get("sold_at") or "").strip()
            raw_condition = str(sale.get("condition") or "").strip()
            condition_map = {
                "pre-owned": "Used",
                "used": "Used",
                "brand new": "New",
                "new": "New",
                "new (other)": "Like New",
                "open box": "Like New",
                "refurbished": "Refurbished",
            }
            condition = condition_map.get(raw_condition.lower(), raw_condition)
            title = str(sale.get("title") or "").strip()

            try:
                price = float(sold_price.get("value"))
                postage_value = shipping.get("value")
                postage = float(postage_value) if postage_value is not None else 0.0
                parsed_date = datetime.fromisoformat(sold_date)
                if parsed_date.tzinfo is None:
                    parsed_date = parsed_date.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                skipped += 1
                skip_reasons["invalid_price_shipping_or_sold_date"] += 1
                continue

            reason = None
            if flags:
                reason = "provider_flagged_sale"
            elif not is_standalone_resale_item(title):
                reason = "non_standalone_sale"
            elif not is_primary_product_sale(title, product["category"], brand, model):
                reason = "not_primary_product"
            elif not title_matches_product(title, brand, model):
                reason = "product_model_mismatch"
            elif target_capacity is not None and extract_storage_capacity(title) != target_capacity:
                reason = "storage_capacity_mismatch"
            elif not title or not sale_id or not condition:
                reason = "missing_title_item_id_or_condition"
            elif not url.startswith("https://www.ebay."):
                reason = "invalid_or_non_ebay_listing_url"
            elif price <= 0 or sold_price.get("currency") != "GBP":
                reason = "invalid_price_or_non_gbp_currency"
            elif shipping.get("currency") not in (None, "GBP"):
                reason = "non_gbp_shipping_currency"
            elif sale.get("best_offer_accepted") and not sale.get("best_offer_price_known"):
                reason = "accepted_best_offer_price_hidden"

            if reason:
                skipped += 1
                skip_reasons[reason] += 1
                continue

            duplicate = connection.execute(
                "SELECT id FROM completed_sales WHERE marketplace=? AND external_sale_id=?",
                ("eBay UK", sale_id),
            ).fetchone()
            if duplicate:
                skipped += 1
                skip_reasons["duplicate_sale"] += 1
                continue

            connection.execute(
                """INSERT INTO completed_sales
                   (product_id, marketplace, external_sale_id, title, sale_price,
                    postage_price, condition, sold_at, listing_url, data_source, verified)
                   VALUES (?, 'eBay UK', ?, ?, ?, ?, ?, ?, ?, 'soldcomps_api', 1)""",
                (product_id, sale_id, title, price, postage, condition,
                 parsed_date.isoformat(), url),
            )
            imported += 1
        connection.commit()

    return {
        "product_id": product_id,
        "query": query,
        "provider": "SoldComps.io",
        "provider_sales_found": payload.get("count", 0),
        "sales_returned": len(payload.get("items") or []),
        "sales_imported": imported,
        "sales_skipped": skipped,
        "sales_skipped_by_reason": dict(skip_reasons),
        "provider_stats": stats,
        "credits": payload.get("credits"),
        "message": "Imported provider-sourced completed sales. Check product/model match before relying on the valuation; provider results are not an appraisal or guarantee.",
        "attribution": {"text": "Sold data by SoldComps.io", "url": "https://www.soldcomps.io"},
    }



def _select_candidate_products(connection, limit):
    """Choose products with real complete-item listings, not accessory-only traffic."""
    rows = connection.execute(
        """
        SELECT p.id, p.brand, p.model, p.category, l.title
        FROM products p
        JOIN listings l ON l.product_id=p.id
        WHERE p.brand IS NOT NULL
          AND p.model IS NOT NULL
          AND length(trim(p.model)) >= 2
          AND l.listing_status='active'
          AND COALESCE(l.is_demo, 0)=0
          AND NOT EXISTS (
              SELECT 1 FROM completed_sales cs
              WHERE cs.product_id=p.id AND cs.verified=1
          )
        ORDER BY p.id
        """
    ).fetchall()

    candidates = {}
    for row in rows:
        brand, model, category = row["brand"], row["model"], row["category"]
        title = row["title"] or ""
        if not is_standalone_resale_item(title):
            continue
        if not is_primary_product_sale(title, category, brand, model):
            continue
        product_id = int(row["id"])
        if product_id not in candidates:
            candidates[product_id] = {
                "id": product_id, "brand": brand, "model": model,
                "category": category, "active_listings": 0,
            }
        candidates[product_id]["active_listings"] += 1

    return sorted(
        candidates.values(),
        key=lambda item: (-item["active_listings"], item["id"])
    )[:limit]


@router.post("/batch/sync-candidates")
def sync_candidate_products(
    product_limit: int = Query(default=3, ge=1, le=3),
    sales_limit: int = Query(default=5, ge=3, le=5),
    x_admin_token: str | None = Header(default=None),
):
    """Sync a small capped batch of products with no verified completed sales.

    Maximum provider-credit exposure per request is 3 searches x (20 search
    credits + 5 returned-sale credits) = 75 credits. Calls remain explicit and
    require the staging admin token.
    """
    _authorise(x_admin_token)
    with closing(get_connection()) as connection:
        candidates = _select_candidate_products(connection, product_limit)

    results = []
    for product in candidates:
        try:
            results.append(sync_product_sales(
                int(product["id"]), sales_limit, x_admin_token
            ))
        except HTTPException as error:
            results.append({
                "product_id": int(product["id"]),
                "brand": product["brand"],
                "model": product["model"],
                "error": error.detail,
                "status_code": error.status_code,
            })

    return {
        "provider": "SoldComps.io",
        "products_considered": len(candidates),
        "products_synced": sum(1 for result in results if "error" not in result),
        "maximum_credit_exposure": product_limit * (20 + sales_limit),
        "results": results,
        "message": "Review model and capacity matching before relying on any valuation. Provider data is not an appraisal or guarantee.",
    }
