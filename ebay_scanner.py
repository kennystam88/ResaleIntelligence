"""eBay UK active-listing discovery through the official Browse API only."""
import base64
import json
import logging
import os
import re
import time
from dotenv import load_dotenv
from contextlib import closing
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from database import get_connection
from product_identifier import identify_product
from listing_freshness import FRESHNESS_HOURS

# Load local .env for direct scanner use; hosted environments use service env vars.
load_dotenv()

LOGGER = logging.getLogger("resale_intelligence.ebay_scanner")
TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
OAUTH_SCOPE = "https://api.ebay.com/oauth/api_scope"
_STATUS = {"configured": False, "last_started": None, "last_finished": None,
           "last_error": None, "last_added": 0, "total_added": 0}
_TOKEN = None
_TOKEN_EXPIRES_AT = 0

# Broad starting coverage. Tune these through EBAY_SEARCH_TERMS in .env.
DEFAULT_SEARCH_TERMS = [
    "cordless drill", "impact driver", "angle grinder", "power tool", "LEGO Technic",
    "PlayStation 5 console", "Nintendo Switch console", "mirrorless camera", "camera lens",
    "coffee machine", "Dyson vacuum", "pressure washer", "lawn mower",
    "mountain bike components", "guitar effects pedal", "graphics card",
    "NVMe SSD", "DDR4 RAM", "gaming mini PC", "iPhone",
]


def scanner_settings():
    terms = [x.strip() for x in os.getenv("EBAY_SEARCH_TERMS", "").split(",") if x.strip()]
    minimum = float(os.getenv("EBAY_MIN_PRICE_GBP", "15"))
    maximum = float(os.getenv("EBAY_MAX_PRICE_GBP", "80"))
    return {"client_id": os.getenv("EBAY_CLIENT_ID", "").strip(),
            "client_secret": os.getenv("EBAY_CLIENT_SECRET", "").strip(),
            "configured": bool(os.getenv("EBAY_CLIENT_ID", "").strip() and os.getenv("EBAY_CLIENT_SECRET", "").strip()),
            "search_terms": terms or DEFAULT_SEARCH_TERMS,
            "min_price": minimum, "max_price": maximum,
            "scan_interval_seconds": max(300, int(os.getenv("EBAY_SCAN_INTERVAL_SECONDS", "900")))}


def get_scanner_status():
    settings = scanner_settings()
    _STATUS["configured"] = settings["configured"]
    return {**_STATUS, "marketplace": "EBAY_GB", "search_terms": settings["search_terms"],
            "min_price": settings["min_price"], "max_price": settings["max_price"],
            "scan_interval_seconds": settings["scan_interval_seconds"]}


def _http_json(url, data=None, headers=None):
    request = Request(url, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:1000]
        raise RuntimeError(f"eBay API returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(f"Could not reach eBay API: {error.reason}") from error


def _get_access_token(settings):
    global _TOKEN, _TOKEN_EXPIRES_AT
    if _TOKEN and time.time() < _TOKEN_EXPIRES_AT - 60:
        return _TOKEN
    basic = base64.b64encode(f"{settings['client_id']}:{settings['client_secret']}".encode()).decode("ascii")
    body = urlencode({"grant_type": "client_credentials", "scope": OAUTH_SCOPE}).encode("ascii")
    response = _http_json(TOKEN_URL, data=body, headers={"Authorization": f"Basic {basic}",
        "Content-Type": "application/x-www-form-urlencoded"})
    _TOKEN = response["access_token"]
    _TOKEN_EXPIRES_AT = time.time() + int(response.get("expires_in", 7200))
    return _TOKEN


def _canonical_ebay_url(url):
    """Remove search tracking parameters so one eBay item has one stored URL."""
    parsed = urlsplit(str(url or ""))
    match = __import__("re").search(r"/itm/(?:[^/]+/)?(\d+)", parsed.path)
    if match:
        return f"https://www.ebay.co.uk/itm/{match.group(1)}"
    return str(url or "")


def _search_items(token, term, min_price, max_price):
    params = {"q": term, "limit": "50", "filter": f"price:[{min_price}..{max_price}],priceCurrency:GBP"}
    response = _http_json(f"{SEARCH_URL}?{urlencode(params)}", headers={
        "Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": "EBAY_GB", "Accept": "application/json"})
    return response.get("itemSummaries", [])


def _get_or_create_product(connection, identity):
    """Reuse a product only when brand and model are both confidently identified.

    This prevents every listing for the same identifiable model from being
    treated as a separate product, while avoiding unsafe fuzzy merges.
    """
    brand = identity.get("brand")
    model = identity.get("model")
    category = identity.get("category")

    # Never attach packaging, parts or accessory listings to the underlying
    # device/tool product. They require their own separate comparable dataset.
    if identity.get("is_resale_item") is False or not brand or not model:
        return None

    if brand and model:
        # Match formatting variants without merging distinct model families.
        # E.g. legacy "PlayStation5" and current "PlayStation 5" represent
        # the same model, but "iPhone 14 Pro" remains distinct from "iPhone 14".
        normalise_model = lambda value: re.sub(r"[^a-z0-9]", "", str(value or "").casefold())
        candidates = connection.execute(
            """
            SELECT id, model FROM products
            WHERE lower(brand)=lower(?)
            ORDER BY id
            """,
            (brand,)
        ).fetchall()
        existing = next(
            (row for row in candidates if normalise_model(row["model"]) == normalise_model(model)),
            None,
        )
        if existing:
            if category and category != "Other / Unclassified":
                connection.execute(
                    "UPDATE products SET category=? WHERE id=?",
                    (category, existing["id"]),
                )
            return existing["id"]

    cursor = connection.execute(
        "INSERT INTO products (brand,model,category,description) VALUES (?,?,?,?)",
        (brand, model, category, "Discovered through eBay Browse API")
    )
    return cursor.lastrowid


def scan_once():
    settings = scanner_settings()
    if not settings["configured"]:
        raise RuntimeError("Set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET to enable live scanning.")
    if settings["min_price"] < 0 or settings["max_price"] <= settings["min_price"]:
        raise RuntimeError("eBay scan price limits are invalid.")
    _STATUS["last_started"] = datetime.now(timezone.utc).isoformat()
    seen_at = datetime.now(timezone.utc)
    token = _get_access_token(settings)
    added = 0
    with closing(get_connection()) as connection:
        for term in settings["search_terms"]:
            for item in _search_items(token, term, 0, settings["max_price"]):
                url, title = item.get("itemWebUrl"), item.get("title")
                price_value = (item.get("price") or {}).get("value")
                if not url or not title or price_value is None:
                    continue
                try:
                    item_price = float(price_value)
                except (TypeError, ValueError):
                    continue
                shipping_values = []
                for option in item.get("shippingOptions") or []:
                    try:
                        value = (option.get("shippingCost") or {}).get("value")
                        if value is not None:
                            shipping_values.append(float(value))
                    except (TypeError, ValueError):
                        continue
                acquisition = item_price + (min(shipping_values) if shipping_values else 0.0)
                canonical_url = _canonical_ebay_url(url)
                item_match = __import__("re").search(r"/itm/(\d+)", canonical_url)
                if item_match:
                    item_pattern = f"%/itm/{item_match.group(1)}%"
                    existing = connection.execute(
                        """SELECT id FROM listings
                           WHERE listing_url=? OR listing_url LIKE ?
                           ORDER BY id DESC LIMIT 1""",
                        (canonical_url, item_pattern)
                    ).fetchone()
                else:
                    existing = connection.execute(
                        "SELECT id FROM listings WHERE listing_url=? ORDER BY id DESC LIMIT 1",
                        (canonical_url,)
                    ).fetchone()
                condition = item.get("condition") or "Unknown"
                in_budget = settings["min_price"] <= acquisition <= settings["max_price"]
                if not in_budget:
                    if existing:
                        connection.execute("""UPDATE listings SET title=?, purchase_price=?,
                            condition=?, listing_status='outside_budget', last_seen_at=? WHERE id=?""",
                            (title, acquisition, condition, seen_at.isoformat(), existing["id"]))
                    continue
                identity = identify_product(title, condition)
                product_id = _get_or_create_product(connection, identity)
                if existing:
                    # Refresh product association as well as price/title. A
                    # changed listing must not retain an obsolete product link.
                    connection.execute(
                        """UPDATE listings
                           SET product_id=?, title=?, purchase_price=?, condition=?, listing_status='active', last_seen_at=?
                           WHERE id=?""",
                        (product_id, title, acquisition, condition, seen_at.isoformat(), existing["id"])
                    )
                    continue
                connection.execute("INSERT INTO listings (product_id,marketplace,title,listing_url,purchase_price,condition,is_demo,last_seen_at) VALUES (?,?,?,?,?,?,0,?)",
                    (product_id, "eBay UK", title, canonical_url, acquisition, condition, seen_at.isoformat()))
                added += 1
        # Search results are capped, so absence only means the listing has not
        # been seen recently. It does not establish that the item has ended.
        connection.execute("""UPDATE listings SET listing_status='stale'
            WHERE marketplace='eBay UK' AND COALESCE(is_demo, 0)=0 AND listing_status='active'
            AND (last_seen_at IS NULL OR last_seen_at < ?)""",
            ((seen_at - timedelta(hours=FRESHNESS_HOURS)).isoformat(),))
        connection.commit()
    _STATUS.update(last_finished=datetime.now(timezone.utc).isoformat(), last_added=added,
                   total_added=_STATUS["total_added"] + added, last_error=None)
    return added


async def run_scanner_forever():
    import asyncio
    while True:
        settings = scanner_settings()
        _STATUS["configured"] = settings["configured"]
        if settings["configured"]:
            try:
                count = await asyncio.to_thread(scan_once)
                LOGGER.info("eBay UK scan completed; saved %s new listings.", count)
            except Exception as error:
                _STATUS["last_error"] = str(error)
                _STATUS["last_finished"] = datetime.now(timezone.utc).isoformat()
                LOGGER.exception("eBay UK scan failed.")
        await asyncio.sleep(settings["scan_interval_seconds"])
