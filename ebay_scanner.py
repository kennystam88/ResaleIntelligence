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
from workspace_data import saved_rules, load_workspace
from focused_search import FOCUSED_TERMS, focused_candidate, focused_search_enabled, review_candidate

# Load local .env for direct scanner use; hosted environments use service env vars.
load_dotenv()

LOGGER = logging.getLogger("resale_intelligence.ebay_scanner")
TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
OAUTH_SCOPE = "https://api.ebay.com/oauth/api_scope"
_STATUS = {"configured": False, "last_started": None, "last_finished": None,
           "last_error": None, "last_partial_error": None, "last_added": 0,
           "total_added": 0, "last_searches_succeeded": 0,
           "last_searches_failed": 0, "last_searches_attempted": 0,
           "last_searches_skipped": 0, "last_results_received": 0}
_TOKEN = None
_TOKEN_EXPIRES_AT = 0

DEFAULT_SEARCH_TERMS = FOCUSED_TERMS
FOCUSED_BATCH_SIZE = 20
SEARCH_PAGE_SIZE = 200


def scan_terms_for_cycle(terms, interval_seconds, now=None):
    """Rotate batches to keep daily request volume near the previous level."""
    if len(terms) <= FOCUSED_BATCH_SIZE:
        return terms
    batches = (len(terms) + FOCUSED_BATCH_SIZE - 1) // FOCUSED_BATCH_SIZE
    slot = int((time.time() if now is None else now) // max(300, interval_seconds)) % batches
    return terms[slot * FOCUSED_BATCH_SIZE:(slot + 1) * FOCUSED_BATCH_SIZE]


def focused_mode():
    if not focused_search_enabled():
        return False
    workspace = load_workspace()["workspace"]
    # Explicit workspace searches and category choices remain available.
    return not workspace.get("rules", {}).get("categories") and not any(
        s.get("enabled", True) for s in workspace.get("searches", [])) and not (
        workspace.get("lab_settings", {}).get("misspelling_searches") or
        workspace.get("lab_settings", {}).get("clearance_searches"))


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


def apply_buying_rules(settings, rules):
    if not rules:
        return settings
    settings = {**settings, "min_price": rules.min_buy, "max_price": rules.max_buy}
    if rules.categories:
        special = {"power tool": "Power Tools", "cordless drill": "Power Tools",
                   "impact driver": "Power Tools", "angle grinder": "Power Tools",
                   "mountain bike components": "Bicycles and Fitness",
                   "guitar effects pedal": "Musical Instruments"}
        classified = [(term, special.get(term.casefold(), identify_product(term)["category"]))
                      for term in settings["search_terms"]]
        settings["search_terms"] = [term for term, category in classified if category in rules.categories]
        defaults = {"Power Tools": "cordless drill", "Hand Tools": "socket set", "Collectibles": "LEGO Technic",
                    "Games Consoles": "PlayStation 5 console", "Cameras": "mirrorless camera",
                    "Home Appliances": "Dyson vacuum", "Garden Equipment": "lawn mower",
                    "Bicycles and Fitness": "mountain bike components", "Musical Instruments": "guitar",
                    "Computer Components": "graphics card", "Computers": "gaming mini PC",
                    "Phones and Tablets": "iPhone", "Audio": "headphones", "Networking": "wifi router",
                    "Baby and Kids": "pushchair"}
        present = {category for _, category in classified}
        settings["search_terms"] += [defaults[category] for category in rules.categories
                                     if category not in present and category in defaults]
    return settings


def apply_studio_preferences(settings):
    saved = load_workspace()
    if not saved["version"]:
        return settings
    workspace = saved["workspace"]
    searches = workspace.get("searches", [])
    disabled = {s["term"].casefold() for s in searches if not s.get("enabled", True)}
    terms = [t for t in settings["search_terms"] if t.casefold() not in disabled]
    for search in searches:
        if search.get("enabled", True) and search["term"].casefold() not in {t.casefold() for t in terms}:
            terms.append(search["term"])
    lab = workspace.get("lab_settings", {})
    if lab.get("misspelling_searches"):
        from opportunity_lab import spelling_variants
        terms += [t for t in spelling_variants(terms) if t.casefold() not in {x.casefold() for x in terms}][:10]
    if lab.get("clearance_searches"):
        terms += [t for t in ("job lot tools", "camera clearance", "console job lot") if t not in terms]
    minutes = workspace.get("studio_settings", {}).get("scan_minutes")
    return {**settings, "search_terms": terms,
            "scan_interval_seconds": minutes * 60 if minutes else settings["scan_interval_seconds"]}


def record_listing_price(connection, listing_id, price, observed_at):
    previous = connection.execute("SELECT price FROM listing_price_history WHERE listing_id=? "
                                  "ORDER BY id DESC LIMIT 1", (listing_id,)).fetchone()
    if not previous or round(float(previous["price"]), 2) != round(float(price), 2):
        connection.execute("INSERT INTO listing_price_history (listing_id, price, observed_at) VALUES (?, ?, ?)",
                           (listing_id, round(float(price), 2), observed_at))


def get_scanner_status():
    settings = apply_studio_preferences(apply_buying_rules(scanner_settings(), saved_rules()))
    _STATUS["configured"] = settings["configured"]
    return {**_STATUS, "marketplace": "EBAY_GB", "search_terms": settings["search_terms"],
            "min_price": settings["min_price"], "max_price": settings["max_price"],
            "scan_interval_seconds": settings["scan_interval_seconds"],
            "focused_search": focused_mode(), "batch_size": FOCUSED_BATCH_SIZE,
            "coverage_minutes": ((len(settings["search_terms"]) + FOCUSED_BATCH_SIZE - 1)
                                 // FOCUSED_BATCH_SIZE * settings["scan_interval_seconds"] // 60
                                 if focused_mode() else None)}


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
    params = {
        "q": term,
        "limit": str(SEARCH_PAGE_SIZE),
        "sort": "price",
        "filter": f"price:[{min_price}..{max_price}],priceCurrency:GBP",
    }
    response = _http_json(f"{SEARCH_URL}?{urlencode(params)}", headers={
        "Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": "EBAY_GB", "Accept": "application/json"})
    if not isinstance(response, dict):
        raise RuntimeError("eBay search response was not a JSON object.")
    items = response.get("itemSummaries", [])
    if not isinstance(items, list):
        raise RuntimeError("eBay search response contained an invalid itemSummaries value.")
    return items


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
    focus = focused_mode()
    # Revisit older discoveries after identification rules improve.
    with closing(get_connection()) as connection:
        pending = connection.execute("""SELECT id, title, condition FROM listings
            WHERE product_id IS NULL AND COALESCE(is_demo,0)=0 AND listing_status='active'
            AND marketplace='eBay UK' ORDER BY id DESC""").fetchall()
        for listing in pending:
            identity = identify_product(listing["title"], listing["condition"])
            if identity["is_resale_item"] and identity["brand"] and identity["model"]:
                product_id = _get_or_create_product(connection, identity)
                connection.execute("UPDATE listings SET product_id=? WHERE id=?", (product_id, listing["id"]))
        connection.commit()
    settings = apply_studio_preferences(apply_buying_rules(scanner_settings(), saved_rules()))
    if not settings["search_terms"]:
        raise RuntimeError("No search terms match the selected categories.")
    if not settings["configured"]:
        raise RuntimeError("Set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET to enable live scanning.")
    if settings["min_price"] < 0 or settings["max_price"] <= settings["min_price"]:
        raise RuntimeError("eBay scan price limits are invalid.")
    _STATUS.update(
        last_started=datetime.now(timezone.utc).isoformat(),
        last_error=None,
        last_partial_error=None,
        last_searches_succeeded=0,
        last_searches_failed=0,
        last_searches_attempted=0,
        last_searches_skipped=0,
        last_results_received=0,
    )
    seen_at = datetime.now(timezone.utc)
    token = _get_access_token(settings)
    added = 0
    searches_succeeded = 0
    searches_attempted = 0
    search_errors = []
    results_received = 0
    with closing(get_connection()) as connection:
        terms = settings["search_terms"]
        if focus:
            from category_research import prioritise_researched_terms
            sales = connection.execute("""SELECT p.brand, p.model, s.sold_at
                FROM completed_sales s JOIN products p ON p.id=s.product_id
                WHERE s.verified=1""").fetchall()
            terms = prioritise_researched_terms(terms, sales)
            terms = scan_terms_for_cycle(terms, settings["scan_interval_seconds"])
        for term in terms:
            searches_attempted += 1
            try:
                items = _search_items(token, term, 0, settings["max_price"])
            except (RuntimeError, ValueError, TimeoutError) as error:
                search_errors.append(f"{term}: {error}")
                LOGGER.warning("eBay search failed for term %r: %s", term, error)
                if isinstance(error, TimeoutError) or (
                    isinstance(error, RuntimeError)
                    and (
                        "Could not reach eBay API:" in str(error)
                        or re.search(r"\bHTTP (?:401|403|429|5\d\d)\b", str(error))
                    )
                ):
                    break
                continue
            searches_succeeded += 1
            results_received += len(items)
            for item in items:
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
                shipping_cost = min(shipping_values) if shipping_values else None
                acquisition = item_price + (shipping_cost or 0.0)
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
                ends_at = item.get("itemEndDate")
                buying_options = json.dumps(item.get("buyingOptions") or [])
                location = item.get("itemLocation") or {}
                location_label = ", ".join(str(location[k]) for k in ("city", "postalCode", "country") if location.get(k))
                seller_label = (item.get("seller") or {}).get("username") or ""
                listing_created = item.get("itemCreationDate")
                if existing:
                    record_listing_price(connection, existing["id"], acquisition, seen_at.isoformat())
                in_budget = (
                    item_price <= settings["max_price"]
                    if shipping_cost is None
                    else settings["min_price"] <= acquisition <= settings["max_price"]
                )
                if not in_budget:
                    if existing:
                        connection.execute("""UPDATE listings SET title=?, purchase_price=?,
                            shipping_cost=?, condition=?, listing_status='outside_budget', last_seen_at=?, ends_at=?, buying_options=?, location_label=?, seller_label=?, listing_created_at=? WHERE id=?""",
                            (title, acquisition, shipping_cost, condition, seen_at.isoformat(), ends_at, buying_options, location_label, seller_label, listing_created, existing["id"]))
                    continue
                identity = identify_product(title, condition)
                if focus and not focused_candidate(title, identity, condition) and not review_candidate(
                    title, identity, condition
                ):
                    continue
                product_id = _get_or_create_product(connection, identity)
                if existing:
                    # Refresh product association as well as price/title. A
                    # changed listing must not retain an obsolete product link.
                    connection.execute(
                        """UPDATE listings
                           SET product_id=?, title=?, purchase_price=?, shipping_cost=?, condition=?, listing_status='active', last_seen_at=?, ends_at=?, buying_options=?, location_label=?, seller_label=?, listing_created_at=?
                           WHERE id=?""",
                        (product_id, title, acquisition, shipping_cost, condition, seen_at.isoformat(), ends_at, buying_options, location_label, seller_label, listing_created, existing["id"])
                    )
                    continue
                inserted = connection.execute("INSERT INTO listings (product_id,marketplace,title,listing_url,purchase_price,shipping_cost,condition,is_demo,last_seen_at,ends_at,buying_options,location_label,seller_label,listing_created_at) VALUES (?,?,?,?,?,?,?,0,?,?,?,?,?,?)",
                    (product_id, "eBay UK", title, canonical_url, acquisition, shipping_cost, condition, seen_at.isoformat(), ends_at, buying_options, location_label, seller_label, listing_created))
                record_listing_price(connection, inserted.lastrowid, acquisition, seen_at.isoformat())
                added += 1
        _STATUS.update(
            last_searches_succeeded=searches_succeeded,
            last_searches_failed=len(search_errors),
            last_searches_attempted=searches_attempted,
            last_searches_skipped=len(terms) - searches_attempted,
            last_results_received=results_received,
        )
        if not searches_succeeded:
            details = "; ".join(search_errors[:3])
            raise RuntimeError(
                f"All {searches_attempted} attempted eBay searches failed "
                f"({len(terms) - searches_attempted} skipped). First errors: {details}"
            )
        # Search results are capped, so absence only means the listing has not
        # been seen recently. It does not establish that the item has ended.
        connection.execute("""UPDATE listings SET listing_status='stale'
            WHERE marketplace='eBay UK' AND COALESCE(is_demo, 0)=0 AND listing_status='active'
            AND (last_seen_at IS NULL OR last_seen_at < ?)""",
            ((seen_at - timedelta(hours=FRESHNESS_HOURS)).isoformat(),))
        connection.commit()
    partial_error = None
    if search_errors:
        partial_error = (
            f"{len(search_errors)} of {searches_attempted} attempted eBay searches failed"
            f" ({len(terms) - searches_attempted} skipped): "
            + "; ".join(search_errors[:3])
        )
    _STATUS.update(
        last_finished=datetime.now(timezone.utc).isoformat(),
        last_added=added,
        total_added=_STATUS["total_added"] + added,
        last_error=None,
        last_partial_error=partial_error,
    )
    if partial_error:
        LOGGER.warning("eBay scan completed with partial failures: %s", partial_error)
    return added


async def run_scanner_forever():
    import asyncio
    while True:
        settings = scanner_settings()
        try:
            settings = apply_studio_preferences(settings)
        except Exception:
            LOGGER.exception("Could not load saved monitoring preferences.")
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
