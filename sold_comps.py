"""Sold-comparable ingestion via SoldComps.io.

This is an optional third-party provider, not an eBay API. Calls are explicit,
admin-authenticated and limited to one product per request to control credits.
Only GBP sales with known prices and no provider exclusion flags are stored.
"""
import hmac
import json
import os
from contextlib import closing
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, Header, HTTPException, Query

from database import get_connection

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

    query = f'"{brand}" "{model}"'
    payload = _request_sales(query, api_key, limit)
    if payload.get("site") != "EBAY_GB":
        raise HTTPException(status_code=502, detail="Provider returned an unexpected marketplace.")
    stats = payload.get("stats") or {}
    if stats.get("currency") not in (None, "GBP"):
        raise HTTPException(status_code=502, detail="Provider returned non-GBP valuation data.")

    imported = 0
    skipped = 0
    with closing(get_connection()) as connection:
        for sale in payload.get("items") or []:
            flags = sale.get("flags") or []
            sold_price = (sale.get("sold_price") or {})
            shipping = sale.get("shipping") or {}
            url = (sale.get("url") or "").strip()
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
                postage = float(shipping.get("value") or 0)
                parsed_date = datetime.fromisoformat(sold_date).replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                skipped += 1
                continue
            if (
                flags or not title or not url.startswith("https://www.ebay.")
                or not sale_id or not condition or price <= 0
                or sold_price.get("currency") != "GBP"
                or shipping.get("currency") not in (None, "GBP")
                or sale.get("best_offer_accepted") and not sale.get("best_offer_price_known")
            ):
                skipped += 1
                continue
            duplicate = connection.execute(
                "SELECT id FROM completed_sales WHERE marketplace=? AND external_sale_id=?",
                ("eBay UK", sale_id),
            ).fetchone()
            if duplicate:
                skipped += 1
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
        "provider_stats": stats,
        "credits": payload.get("credits"),
        "message": "Imported provider-sourced completed sales. Check product/model match before relying on the valuation; provider results are not an appraisal or guarantee.",
        "attribution": {"text": "Sold data by SoldComps.io", "url": "https://www.soldcomps.io"},
    }
