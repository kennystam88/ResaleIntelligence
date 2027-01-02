"""Resale Intelligence FastAPI dashboard and analysis pipeline."""

import asyncio
import logging
import os
import re
import time
from collections import deque
from urllib.parse import urlsplit
from contextlib import closing
from html import escape

from fastapi import FastAPI, Query, Header, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel, Field
from pathlib import Path
from personal_research import personal_assessments

from database import get_connection, initialise_database
from ebay_scanner import get_scanner_status, run_scanner_forever, focused_mode
from focused_search import focused_candidate, review_candidate
from category_research import category_performance, model_research_links, research_url, RESEARCH_SAMPLES
from ebay_notifications import router as ebay_notifications_router
from sales_data import router as sales_data_router, _authorise
from sold_comps import router as sold_comps_router
from market_valuation import get_market_valuations
from product_matching import extract_storage_capacity, has_storage_capacity, title_matches_product
from opportunity_scoring import score_opportunity
from product_identifier import assess_condition, identify_product, is_primary_product_sale, is_standalone_resale_item
from profit_calculator import calculate_max_purchase_price, calculate_profit
from evidence_queue import build_evidence_queue, build_identification_queue
from sold_collection import run_collection_forever, collection_status
from claude_research import research_listing
from listing_freshness import FRESHNESS_HOURS, is_recently_seen, freshness_summary
from email_alerts import run_email_alerts_forever, email_alert_status
from workspace_data import router as workspace_router, saved_rules, BuyingRules, load_workspace
from manual_marketplaces import router as manual_marketplaces_router
from manual_evaluator import router as manual_evaluator_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("resale_intelligence")

app = FastAPI(
    title="Resale Intelligence",
    description="UK multi-category resale opportunity finder",
    version="0.9.0"
)

# Register eBay Marketplace Account Deletion notification endpoints.
app.include_router(ebay_notifications_router)
app.include_router(sales_data_router)
app.include_router(sold_comps_router)
app.include_router(workspace_router)
app.include_router(manual_marketplaces_router)
app.include_router(manual_evaluator_router)


@app.get("/workspace", response_class=HTMLResponse)
def workspace_page():
    return FileResponse(Path(__file__).with_name("workspace.html"), media_type="text/html")


@app.get("/workspace-studio.js")
def workspace_studio_script():
    return FileResponse(Path(__file__).with_name("workspace-studio.js"), media_type="text/javascript")

@app.get("/workspace-lab.js")
def workspace_lab_script():
    return FileResponse(Path(__file__).with_name("workspace-lab.js"), media_type="text/javascript")

@app.get("/workspace-marketplaces.js")
def workspace_marketplaces_script():
    return FileResponse(Path(__file__).with_name("workspace-marketplaces.js"), media_type="text/javascript")

@app.get("/workspace-daily.js")
def workspace_daily_script():
    return FileResponse(Path(__file__).with_name("workspace-daily.js"), media_type="text/javascript")

@app.get("/api/workspace/evidence/{product_id}")
def workspace_evidence(product_id: int, x_admin_token: str | None = Header(default=None)):
    _authorise(x_admin_token)
    from opportunity_lab import evidence_details
    return evidence_details(product_id)


@app.get("/api/workspace/listing-choices")
def workspace_listing_choices(x_admin_token: str | None = Header(default=None)):
    _authorise(x_admin_token)
    result = opportunities_api(limit=2000, offset=0)
    from studio_insights import market_snapshot, listing_insight, inventory_report, category_durations, search_performance
    from workspace_data import load_workspace
    from opportunity_lab import enrich_opportunities, inventory_checks, weekly_review, budget_plan
    workspace = load_workspace()["workspace"]
    market = market_snapshot(excluded_sale_ids=set(workspace.get("excluded_evidence", [])),
                             approved_sale_ids=set(workspace.get("approved_evidence", [])))
    market["durations"] = category_durations(workspace)
    for row in result["opportunities"]:
        row["insight"] = listing_insight(row, workspace, market)
    enrich_opportunities(result["opportunities"], workspace)
    result["market"] = market
    result["inventory"] = inventory_report(workspace)
    result["search_performance"] = search_performance(workspace)
    result["lab_inventory"] = inventory_checks(workspace)
    result["weekly_review"] = weekly_review(workspace)
    result["budget_plan"] = budget_plan(result["opportunities"], max(0, result["inventory"]["budget_remaining"]))
    from manual_marketplaces import manual_listings
    result["manual_listings"] = manual_listings()
    return result


DEMO_LISTINGS = [
    ("DeWalt", "DCD796 Drill", "Power Tools", "eBay", 35, 65, "Used - Working"),
    ("LEGO", "Technic Set", "Collectibles", "Facebook Marketplace", 40, 75, "Used - Complete"),
    ("Canon", "EOS Camera", "Cameras", "Gumtree", 55, 95, "Used - Working"),
]


def save_demo_calculation(connection, listing_id, purchase_price, resale_price):
    result = calculate_profit(purchase_price, resale_price)
    maximum = calculate_max_purchase_price(resale_price)

    values = (
        resale_price,
        result["selling_fees"],
        result["postage"],
        result["packaging"],
        result["repairs"],
        result["return_allowance"],
        result["selling_fee_rate"],
        result["net_profit"],
        maximum
    )

    latest = connection.execute(
        """
        SELECT id FROM profit_calculations
        WHERE listing_id=?
        ORDER BY id DESC LIMIT 1
        """,
        (listing_id,)
    ).fetchone()

    if latest:
        connection.execute(
            """
            UPDATE profit_calculations
            SET estimated_resale_price=?,
                marketplace_fees=?,
                postage_cost=?,
                packaging_cost=?,
                repair_cost=?,
                return_allowance=?,
                selling_fee_rate=?,
                net_profit=?,
                maximum_purchase_price=?
            WHERE id=?
            """,
            (*values, latest["id"])
        )
    else:
        connection.execute(
            """
            INSERT INTO profit_calculations
            (
                listing_id,
                estimated_resale_price,
                marketplace_fees,
                postage_cost,
                packaging_cost,
                repair_cost,
                return_allowance,
                selling_fee_rate,
                net_profit,
                maximum_purchase_price
            )
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            (listing_id, *values)
        )


def seed_demo_data():
    with closing(get_connection()) as connection:

        for brand, model, category, marketplace, buy, resale, condition in DEMO_LISTINGS:

            title = f"{brand} {model}"

            existing = connection.execute(
                """
                SELECT id FROM listings
                WHERE marketplace=? AND title=? AND is_demo=1
                """,
                (marketplace, title)
            ).fetchone()

            if existing:
                listing_id = existing["id"]

            else:
                product = connection.execute(
                    """
                    INSERT INTO products
                    (brand,model,category,description)
                    VALUES (?,?,?,?)
                    """,
                    (
                        brand,
                        model,
                        category,
                        "Fictional demonstration product; not a live opportunity"
                    )
                )

                listing = connection.execute(
                    """
                    INSERT INTO listings
                    (product_id,marketplace,title,purchase_price,condition,is_demo)
                    VALUES (?,?,?,?,?,1)
                    """,
                    (product.lastrowid, marketplace, title, buy, condition)
                )

                listing_id = listing.lastrowid

                connection.execute(
                    """
                    INSERT INTO analysis_results
                    (listing_id,confidence_score,risk_level,risk_notes,recommendation)
                    VALUES (?,?,?,?,?)
                    """,
                    (
                        listing_id,
                        0,
                        "Unknown",
                        "Fictional demonstration record",
                        "DEMO ONLY"
                    )
                )

            save_demo_calculation(connection, listing_id, buy, resale)

        connection.commit()


@app.on_event("startup")
async def startup():
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        parsed = urlsplit(database_url)
        logger.info(
            "DATABASE_DIAGNOSTIC backend=postgresql host=%s database=%s",
            parsed.hostname or "unknown",
            (parsed.path or "").lstrip("/") or "unknown",
        )
    else:
        logger.warning("DATABASE_DIAGNOSTIC backend=sqlite DATABASE_URL_is_missing_or_empty")

    logger.info("STARTUP_STAGE database_initialise_begin")
    initialise_database()
    logger.info("STARTUP_STAGE database_initialise_complete")

    seed_demo_enabled = os.getenv("SEED_DEMO_DATA", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    if seed_demo_enabled:
        logger.info("STARTUP_STAGE demo_seed_begin")
        seed_demo_data()
        logger.info("STARTUP_STAGE demo_seed_complete")
    else:
        logger.info("STARTUP_STAGE demo_seed_skipped reason=SEED_DEMO_DATA_not_true")

    with closing(get_connection()) as connection:
        counts = {}
        for table in (
            "products", "listings", "price_benchmarks", "completed_sales",
            "profit_calculations", "analysis_results", "ebay_notifications",
        ):
            counts[table] = connection.execute(
                f"SELECT COUNT(*) AS count FROM {table}"
            ).fetchone()["count"]
        logger.info("DATABASE_DIAGNOSTIC startup_seed_complete row_counts=%s", counts)

    app.state.scanner_task = asyncio.create_task(run_scanner_forever())
    app.state.collection_task = asyncio.create_task(run_collection_forever(
        lambda: build_evidence_queue(build_opportunities(), _listing_storage_capacity)))
    app.state.email_task = asyncio.create_task(run_email_alerts_forever(
        lambda: sorted(build_opportunities(), key=opportunity_rank, reverse=True)))


@app.on_event("shutdown")
async def shutdown():
    for name in ("scanner_task", "collection_task", "email_task"):
        task = getattr(app.state, name, None)
        if task:
            task.cancel()


@app.get("/health")
def health_check():
    """Liveness check: the web process is responding."""
    return {"status": "ok", "application": "Resale Intelligence"}


def database_backend():
    """Which kind of database is in use. Never exposes the address or password."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return {"database_type": "sqlite", "database_host": "local file"}
    host = urlsplit(url).hostname or ""
    if host.endswith(".neon.tech"):
        provider = "neon"
    elif "supabase" in host:
        provider = "supabase"
    elif host.startswith("dpg-") or host.endswith(".render.com"):
        provider = "render"
    else:
        provider = "other"
    return {"database_type": "postgresql", "database_host": provider}


@app.get("/ready")
def readiness_check():
    """Readiness check: the application can reach its configured database."""
    try:
        with closing(get_connection()) as connection:
            connection.execute("SELECT 1").fetchone()
    except Exception as error:
        logger.error("READINESS_CHECK_FAILED database_connection_failed: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="Database unavailable.") from error
    return {"status": "ready", "database": "connected", **database_backend()}


@app.get("/scanner/status")
def scanner_status():
    return get_scanner_status()


def _listing_storage_capacity(title):
    capacity = extract_storage_capacity(title)
    if capacity is not None:
        return capacity
    return -1 if has_storage_capacity(title) else None


def _listing_dedupe_key(item):
    """Collapse repeated eBay item IDs despite changing tracking parameters."""
    url = item.get("listing_url") or ""
    parsed = urlsplit(url)
    match = re.search(r"/itm/(?:[^/]+/)?(\d+)", parsed.path)
    if match:
        return ("ebay", match.group(1))
    return (str(item.get("marketplace") or "").casefold(),
            parsed._replace(query="", fragment="").geturl())


def build_opportunities(screening=None):
    configured_rules = saved_rules()
    rules = configured_rules or BuyingRules()
    from workspace_data import load_workspace
    lab_settings = load_workspace()["workspace"].get("lab_settings", {})
    fee_percent = lab_settings.get("marketplace_fee_rates", {}).get(lab_settings.get("selling_channel", "eBay UK"))

    # Fetch and release the listing-query transaction before performing the
    # per-product valuation work. Holding this connection open for the whole
    # loop can block schema changes during a deployment.
    with closing(get_connection()) as connection:
        listings = connection.execute(
            """
            SELECT
                l.id,
                l.product_id,
                l.title,
                l.marketplace,
                l.listing_url,
                l.last_seen_at,
                l.created_at,
                l.ends_at,
                l.buying_options,
                l.location_label,
                l.seller_label,
                l.listing_created_at,
                l.manual_details,
                l.purchase_price,
                l.shipping_cost,
                l.condition,
                l.is_demo,
                p.category,
                p.brand,
                p.model,
                pc.estimated_resale_price,
                pc.postage_cost,
                pc.packaging_cost,
                pc.repair_cost,
                pc.return_allowance,
                pc.selling_fee_rate
            FROM listings l
            LEFT JOIN products p ON p.id=l.product_id
            LEFT JOIN profit_calculations pc
                ON pc.id=(
                    SELECT MAX(pc2.id)
                    FROM profit_calculations pc2
                    WHERE pc2.listing_id=l.id
                )
            WHERE l.listing_status='active'
            ORDER BY l.id DESC
            """
        ).fetchall()

    # Older scans stored the same eBay item repeatedly because Browse API
    # URLs included changing search/tracking parameters. Keep the newest row.
    unique_listings = []
    seen_listing_keys = set()
    for listing in listings:
        listing = dict(listing)
        if (not listing["is_demo"] and listing["marketplace"] == "eBay UK"
                and not is_recently_seen(listing["last_seen_at"])):
            continue
        key = _listing_dedupe_key(listing)
        if key in seen_listing_keys:
            continue
        seen_listing_keys.add(key)
        unique_listings.append(listing)
    listings = unique_listings

    # Keep raw discoveries in the database for reference while excluding
    # obvious accessories and components from the opportunity shortlist.
    screened = []
    excluded = 0
    outside_focus = 0
    excluded_condition = 0
    focus = focused_mode()
    for item in listings:
        identity = identify_product(item["title"], item["condition"])
        if item["manual_details"] and title_matches_product(item["title"], item["brand"], item["model"]):
            identity.update(brand=item["brand"], model=item["model"], category=item["category"],
                            confidence=0.9, is_resale_item=is_standalone_resale_item(item["title"]) and
                            is_primary_product_sale(item["title"], item["category"], item["brand"], item["model"]))
        if configured_rules and configured_rules.categories and identity["category"] not in configured_rules.categories and not item["is_demo"]:
            continue
        primary = identity["is_resale_item"] and is_primary_product_sale(
            item["title"], item["category"], item["brand"], item["model"])
        if not item["is_demo"] and not primary:
            excluded += 1
            continue
        if (focus and not item["is_demo"] and item["marketplace"] == "eBay UK"
                and not focused_candidate(item["title"], identity, item["condition"])):
            if review_candidate(item["title"], identity, item["condition"]):
                outside_focus += 1
                identity = {**identity, "outside_focused_model": True}
            else:
                excluded_condition += 1
                continue
        screened.append((item, identity))
    if screening is not None:
        screening["excluded"] = excluded
        screening["outside_focus"] = outside_focus
        screening["excluded_condition"] = excluded_condition
        screening["discovered"] = len(listings)
    listings = [item for item, identity in screened]

    valuation_requests = list(dict.fromkeys(
        (item["product_id"], item["condition"], _listing_storage_capacity(item["title"]))
        for item in listings
        if item["product_id"]
    ))
    evidence_workspace = load_workspace()["workspace"]
    valuations = get_market_valuations(valuation_requests,
        excluded_sale_ids=set(evidence_workspace.get("excluded_evidence", [])),
        approved_sale_ids=set(evidence_workspace.get("approved_evidence", [])))

    result_rows = []

    for item, identity in screened:
        condition = assess_condition(item["condition"], item["title"])
        shipping_unknown = item["marketplace"] == "eBay UK" and item["shipping_cost"] is None

        valuation = (
            valuations.get((item["product_id"], item["condition"], _listing_storage_capacity(item["title"])))
            if item["product_id"]
            else {
                "valuation_available": False,
                "reason": "Cannot match a product record. Confirm the exact brand and model."
                          if not identity.get("brand") or not identity.get("model")
                          else "Product identified but no saved product match. Awaiting the next scan."
            }
        )

        resale = (
            item["estimated_resale_price"]
            if item["is_demo"]
            else (
                valuation.get("median_price")
                if valuation.get("valuation_available")
                else None
            )
        )

        if resale is None and item["is_demo"]:
            resale = item["estimated_resale_price"]

        profit = None
        maximum_buy = None
        scenarios = None
        scoring_valuation = valuation

        if item["is_demo"] and resale is not None:
            scoring_valuation = {
                "valuation_available": False,
                "confidence_score": 0,
                "sales_count": 0
            }

        if resale is not None and not shipping_unknown:
            costs = dict(selling_fee_rate=rules.fee_rate, postage_cost=rules.postage,
                         packaging_cost=rules.packaging, repair_cost=rules.repairs,
                         return_allowance=rules.returns,
                         purchase_shipping_cost=float(item["shipping_cost"] or 0))
            if configured_rules is None:
                for field, column in (("selling_fee_rate", "selling_fee_rate"), ("postage_cost", "postage_cost"),
                                      ("packaging_cost", "packaging_cost"), ("repair_cost", "repair_cost"),
                                      ("return_allowance", "return_allowance")):
                    if item[column] is not None:
                        costs[field] = float(item[column])
            if fee_percent is not None and 0 <= fee_percent <= 100:
                costs["selling_fee_rate"] = fee_percent / 100
            profit = calculate_profit(float(item["purchase_price"] or 0), float(resale),
                                      minimum_profit=rules.min_profit, minimum_roi=rules.min_roi, **costs)
            maximum_buy = calculate_max_purchase_price(float(resale), target_profit=rules.min_profit,
                                                       minimum_roi=rules.min_roi, **costs)
            if valuation.get("valuation_available"):
                scenarios = {}
                for name, price in (("conservative", valuation.get("minimum_price")),
                                    ("expected", resale), ("optimistic", valuation.get("maximum_price"))):
                    if price is not None:
                        scenarios[name] = calculate_profit(float(item["purchase_price"] or 0), float(price),
                            minimum_profit=rules.min_profit, minimum_roi=rules.min_roi, **costs)["net_profit"]

        score = score_opportunity(
            profit,
            scoring_valuation,
            identity,
            condition,
            buy_min=rules.min_buy,
            buy_max=rules.max_buy
        )
        if profit is None and valuation.get("reason"):
            score["reasons"].append(valuation["reason"])

        if shipping_unknown:
            score.update(rating="REVIEW", eligible=False)
            score["reasons"].append(
                "Delivery cost is unknown; net profit and BUY eligibility are withheld."
            )

        if identity.get("outside_focused_model"):
            score.update(rating="REVIEW", eligible=False)
            score["reasons"].append(
                "Outside the focused model list; verify the exact model and gather matching sale evidence."
            )

        if score["eligible"] and not (identity.get("brand") and identity.get("model")
                and title_matches_product(item["title"], item["brand"], item["model"])):
            score.update(eligible=False, rating="REVIEW")
            score["reasons"].append("Exact product model needs confirmation")

        if item["manual_details"] and not is_recently_seen(item["last_seen_at"]):
            score.update(eligible=False, rating="REVIEW")
            score["reasons"].append("Manually recorded listing needs an availability check")

        if item["is_demo"]:
            score.update(
                rating="DEMO",
                eligible=False,
                reasons=[
                    "Fictional demonstration listing; not a real opportunity."
                ]
            )

        result_rows.append({
            "item": item,
            "identity": identity,
            "condition": condition,
            "valuation": {
                key: valuation[key]
                for key in (
                    "valuation_available", "median_price", "sales_count",
                    "recent_sales_count", "exact_matches", "adjusted_matches",
                    "confidence_score", "freshness", "reason", "storage_capacity_gb",
                    "mismatched_sales_excluded", "outliers_removed", "minimum_price", "maximum_price",
                    "provisional_price", "provisional_adjusted_matches"
                )
                if key in valuation
            },
            "resale": resale,
            "profit": profit,
            "shipping_unknown": shipping_unknown,
            "profit_scenarios": scenarios,
            "demand": {"recent_sales": valuation.get("recent_sales_count", 0), "window_days": 90,
                       "note": "Recent comparable sales are a demand indicator, not time to sell."},
            "maximum_buy": maximum_buy,
            "score": score
        })

    return result_rows


def opportunity_rank(row):
    """Rank actionable, evidenced opportunities by estimated net return."""
    score, valuation, profit = row["score"], row["valuation"], row["profit"] or {}
    return (not bool(row["item"]["is_demo"]), bool(score["eligible"]),
            bool(valuation.get("valuation_available")),
            float(profit.get("net_profit", float("-inf"))),
            float(profit.get("roi", 0)), float(valuation.get("confidence_score", 0)),
            score["score"])


@app.get("/api/sold-collection/status")
def sold_collection_status():
    return collection_status()


@app.post("/api/ai-research/{listing_id}")
def ai_research_listing(listing_id: int, x_admin_token: str | None = Header(default=None)):
    """Ask Claude to research a listing only when verified comps are insufficient."""
    _authorise(x_admin_token)
    with closing(get_connection()) as connection:
        item = connection.execute(
            """SELECT l.id, l.product_id, l.title, l.listing_url, l.purchase_price, l.condition,
                      l.is_demo, p.brand, p.model, p.category
               FROM listings l LEFT JOIN products p ON p.id=l.product_id
               WHERE l.id=? AND l.listing_status='active'""",
            (listing_id,),
        ).fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Active listing not found.")
        if item["is_demo"]:
            raise HTTPException(status_code=422, detail="AI research is unavailable for demo listings.")
        item = dict(item)
        item["verified_sales"] = []
        if item["product_id"]:
            rows = connection.execute(
                """SELECT title, sale_price, condition, sold_at FROM completed_sales
                   WHERE product_id=? AND verified=1 ORDER BY sold_at DESC LIMIT 8""",
                (item["product_id"],),
            ).fetchall()
            item["verified_sales"] = [dict(row) for row in rows]

    valuation = {"sales_count": 0, "recent_sales_count": 0, "confidence_score": 0}
    if item["product_id"]:
        capacity = _listing_storage_capacity(item["title"])
        workspace = load_workspace()["workspace"]
        valuation = get_market_valuations([
            (item["product_id"], item["condition"], capacity)
        ], excluded_sale_ids=set(workspace.get("excluded_evidence", [])),
            approved_sale_ids=set(workspace.get("approved_evidence", []))).get(
                (item["product_id"], item["condition"], capacity), valuation)
    enough_evidence = (
        valuation.get("sales_count", 0) >= 4
        and valuation.get("recent_sales_count", 0) >= 3
        and valuation.get("confidence_score", 0) >= 70
    )
    if enough_evidence:
        raise HTTPException(status_code=409, detail="This listing already has sufficient recent verified evidence.")
    return research_listing(item, valuation)


@app.get("/api/listing-freshness")
def listing_freshness_status():
    return freshness_summary()


@app.get("/api/email-alerts/status")
def email_alerts_status():
    return email_alert_status()


@app.get("/bargains", response_class=HTMLResponse)
def bargains_page():
    rows = sorted((row for row in build_opportunities() if not row["item"]["is_demo"]
                   and row["score"]["eligible"]), key=opportunity_rank, reverse=True)[:10]
    cards = []
    for rank, row in enumerate(rows, 1):
        item, profit, evidence = row["item"], row["profit"], row["valuation"]
        scenarios = row["profit_scenarios"] or {}
        scenario_text = " · ".join(f"{name.title()} £{value:.2f}" for name, value in scenarios.items())
        link = item["listing_url"] or ""
        title = escape(item["title"])
        if link.startswith(("https://www.ebay.", "https://ebay.")):
            title = f'<a href="{escape(link, quote=True)}">{title}</a>'
        cards.append(f'<article><h2>{rank}. {title}</h2><p>Buy £{item["purchase_price"]:.2f} · '
                     f'Estimated resale £{row["resale"]:.2f} · Net profit £{profit["net_profit"]:.2f} · '
                     f'ROI {profit["roi"]:.1f}%</p><p>{evidence.get("sales_count", 0)} comparable sales · '
                     f'Confidence {evidence.get("confidence_score", 0):.0f}/100 · '
                     f'Risk {escape(row["condition"]["risk_level"])}</p>'
                     f'<p>Recent comparable sales: {row["demand"]["recent_sales"]} in 90 days</p>'
                     f'<p>Profit range: {escape(scenario_text or "Unavailable")}</p>'
                     f'<p>Last seen {escape(str(item["last_seen_at"] or "Unknown"))}</p></article>')
    return HTMLResponse("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Top bargains</title>
<style>body{font:16px system-ui;background:#101827;color:#f8fafc;padding:24px}a{color:#fde68a}a:visited{color:#fcd34d}
article{background:#1e293b;padding:16px;margin:16px 0;border-radius:8px}h2{font-size:20px}</style>
<a href="/">Back to dashboard</a><h1>Top 10 bargains</h1>
<p>Eligible listings ranked by estimated net profit, then ROI. Verify condition and costs before buying.</p>"""
        + ("".join(cards) or "<p>No listings currently meet the BUY checks.</p>") + "</html>")


def opportunity_alerts(rows):
    return sorted(
        (row for row in rows if not row["item"]["is_demo"]
         and row["score"]["eligible"] and row["score"]["rating"] == "STRONG"),
        key=opportunity_rank, reverse=True,
    )


@app.get("/api/category-performance")
def category_performance_api():
    return {"categories": category_performance(build_opportunities()),
            "note": "Profit rankings use eligible listings with verified comparable sales."}


@app.get("/research", response_class=HTMLResponse)
def research_page():
    categories = category_performance(build_opportunities())
    def display(value, suffix=""):
        return "Awaiting evidence" if value is None else f"{value:g}{suffix}"
    rows = "".join(
        f"<tr><td>{escape(c['category'])}</td><td>{c['listings']}</td>"
        f"<td>{c['valued']}</td><td>{c['eligible']}</td>"
        f"<td>{'Awaiting evidence' if c['median_net_profit'] is None else '£' + format(c['median_net_profit'], '.2f')}</td>"
        f"<td>{display(c['median_roi'], '%')}</td></tr>" for c in categories)
    samples = "".join(
        f"<li><a href='{escape(research_url(s['query']))}'>{escape(s['query'])}</a> · "
        f"£{s['average']:.2f} average sold price · {s['sell_through']:.2f}% sell-through</li>"
        for s in RESEARCH_SAMPLES)
    links = model_research_links()
    sections = "".join(
        f"<details><summary>{escape(group)}</summary><ul>" + "".join(
            f"<li><a href='{escape(m['url'])}'>{escape(m['query'])}</a></li>"
            for m in links if m["group"] == group) + "</ul></details>"
        for group in dict.fromkeys(m["group"] for m in links))
    return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Category research</title><style>
body{{font:16px system-ui;max-width:1050px;margin:2rem auto;padding:0 1rem;color:#172638;background:#f7f9fc}}
a{{color:#174d9b}} table{{border-collapse:collapse;width:100%;background:white}}
td,th{{padding:.65rem;text-align:left;border-bottom:1px solid #d6dce5}}
details{{background:white;padding:.8rem;margin:.5rem 0}} summary{{cursor:pointer;font-weight:600}}
.scroll{{overflow:auto}} p,li{{line-height:1.55}}</style>
<p><a href="/">Back to dashboard</a> · <a href="/evidence">Sold evidence queue</a></p>
<h1>Category research</h1><p>Compare current listings across the ten research categories.
Profit and return use eligible listings with verified comparable sales. Categories without
enough evidence remain unranked by profit.</p>
<div class="scroll"><table><thead><tr><th>Category</th><th>Listings</th><th>Valued</th>
<th>BUY</th><th>Median net profit</th><th>Median ROI</th></tr></thead><tbody>{rows}</tbody></table></div>
<h2>eBay Product Research samples</h2><p>Manually reviewed UK searches on 20 December 2026
for the preceding 30 days. These broad results include accessories and variants.
They are research context and do not count as verified comparable sales.</p><ul>{samples}</ul>
<h2>Research the 100 target models</h2><p>Open a model in free eBay Product Research.
Check condition, exact specification, sold prices and sell-through before recording
individual completed-sale evidence in the evidence queue.</p>{sections}</html>""")


@app.get("/api/evidence-queue")
def evidence_queue_api(limit: int = Query(default=25, ge=1, le=100)):
    opportunities = build_opportunities()
    queue = build_evidence_queue(opportunities, _listing_storage_capacity)
    identification = build_identification_queue(opportunities)
    return {"total": len(queue), "models": queue[:limit], "identification_total": len(identification),
            "identification": identification[:limit]}


@app.get("/evidence", response_class=HTMLResponse)
def evidence_page():
    opportunities = build_opportunities()
    queue = build_evidence_queue(opportunities, _listing_storage_capacity)
    identification = build_identification_queue(opportunities)
    identity_rows = "".join(
        f'<tr><td>{escape(e["title"])}</td><td>{escape(", ".join(e["missing"]))}</td>'
        f'<td>{e["count"]}</td><td>£{e["lowest_price"]:.2f}</td></tr>'
        for e in identification[:50])
    rows = []
    for entry in queue[:50]:
        rows.append(
            f'<tr><td>{escape(entry["query"])}</td><td>{escape(str(entry["condition"] or "Unknown"))}</td>'
            f'<td>{entry["listing_count"]}</td><td>£{entry["lowest_purchase_price"]:.2f}</td>'
            f'<td>{entry["verified_sales"]} total / {entry["recent_sales"]} recent</td>'
            f'<td><a href="{escape(entry["sold_search_url"], quote=True)}">Search sold listings</a></td></tr>'
        )
    return HTMLResponse("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Sold evidence research</title>
<style>body{font:16px system-ui;background:#101827;color:#f8fafc;padding:24px}a{color:#fde68a}a:visited{color:#fcd34d}
table{border-collapse:collapse;width:100%}td,th{padding:10px;text-align:left;border-bottom:1px solid #475569}
.scroll{overflow:auto}p{max-width:850px;line-height:1.5}</style>
<a href="/">Back to dashboard</a><h1>Sold evidence research</h1>
<p>These models have live listings that need more comparable sales evidence. Search links open eBay's sold listings.
Check the exact model, storage, condition, actual final price and sale date. Search results are research leads;
they are not automatically recorded as verified sales.</p>
<p>Prioritised by number of matching live listings, then recent evidence. Showing up to 50 groups.</p>
<div class="scroll"><table><thead><tr><th>Model</th><th>Condition</th><th>Listings</th><th>Lowest buy</th>
<th>Verified sales</th><th>Research</th></tr></thead><tbody>""" +
        ("".join(rows) or '<tr><td colspan="6">No models currently need research.</td></tr>') +
        "</tbody></table></div><h2>Identification needed</h2>"
        "<p>These listings lack a reliable product match. Confirm the exact model before researching sold prices.</p>"
        "<div class=\"scroll\"><table><thead><tr><th>Listing</th><th>Missing</th><th>Count</th><th>Lowest price</th>"
        "</tr></thead><tbody>" + (identity_rows or '<tr><td colspan="4">No unmatched listings.</td></tr>')
        + "</tbody></table></div></html>")


@app.get("/api/alerts")
def alerts_api():
    alerts = opportunity_alerts(build_opportunities())
    return {"total": len(alerts), "alerts": [
        {"listing_id": row["item"]["id"], "title": row["item"]["title"],
         "listing_url": row["item"]["listing_url"], "net_profit": row["profit"]["net_profit"],
         "score": row["score"]["score"]} for row in alerts
    ]}


@app.get("/api/opportunities")
def opportunities_api(
    limit: int = Query(default=10, ge=1, le=100, description="Maximum records to return (1–100)"),
    offset: int = Query(default=0, ge=0, description="Number of ranked records to skip")
):
    rows = build_opportunities()
    rows.sort(key=opportunity_rank, reverse=True)
    total = len(rows)
    page = rows[offset:offset + limit]

    output = []

    for row in page:

        item = row["item"]
        profit = row["profit"]
        valuation = row["valuation"]
        score = row["score"]

        output.append({
            "listing_id": item["id"],
            "product_id": item["product_id"],
            "category": item["category"],
            "condition": item["condition"],
            "title": item["title"],
            "listing_url": item["listing_url"],
            "last_seen_at": item["last_seen_at"],
            "first_seen_at": item["created_at"],
            "ends_at": item["ends_at"],
            "buying_options": item["buying_options"],
            "location": item["location_label"],
            "seller": item["seller_label"],
            "listing_created_at": item["listing_created_at"],
            "manual": bool(item["manual_details"]),
            "brand": item["brand"],
            "model": item["model"],
            "marketplace": item["marketplace"],
            "purchase_price": item["purchase_price"],
            "shipping_cost": item["shipping_cost"],
            "shipping_unknown": row["shipping_unknown"],
            "resale_estimate": row["resale"],
            "valuation": valuation,
            "net_profit": profit["net_profit"] if profit else None,
            "profit_scenarios": row["profit_scenarios"],
            "demand": row["demand"],
            "roi": profit["roi"] if profit else None,
            "maximum_buy": row["maximum_buy"],
            "opportunity_score": score["score"],
            "rating": score["rating"],
            "eligible": score["eligible"],
            "reasons": score["reasons"],
            "demo": bool(item["is_demo"])
        })

    return {
        "total": total,
        "returned": len(output),
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(output) < total,
        "opportunities": output
    }


@app.get("/api/listing-price-history/{listing_id}")
def listing_price_history(listing_id: int):
    """Observed eBay asking prices, newest first. These are not sold prices."""
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """SELECT h.price, h.observed_at FROM listing_price_history h
               JOIN listings l ON l.id = h.listing_id
               WHERE h.listing_id = ? AND l.marketplace = 'eBay UK'
                 AND COALESCE(l.is_demo, 0) = 0
               ORDER BY h.observed_at DESC, h.id DESC LIMIT 50""",
            (listing_id,),
        ).fetchall()
    return {"history": [{"price": row["price"], "observed_at": row["observed_at"]} for row in rows]}


@app.get("/", response_class=HTMLResponse)
@app.get("/discover", response_class=HTMLResponse)
def discovery_page():
    return FileResponse(Path(__file__).with_name("discover.html"), media_type="text/html")


@app.get("/discover.js")
def discovery_script():
    return FileResponse(Path(__file__).with_name("discover.js"), media_type="text/javascript")


@app.get("/research-workflow.js")
def research_workflow_script():
    return FileResponse(Path(__file__).with_name("research-workflow.js"), media_type="text/javascript")


@app.get("/feature-audit", response_class=HTMLResponse)
def feature_audit_page():
    report = Path(__file__).with_name("FEATURE_AUDIT.md").read_text(encoding="utf-8")
    parts = []
    for block in report.strip().split("\n\n"):
        if block.startswith("## "):
            parts.append("<h2>" + escape(block[3:]) + "</h2>")
        elif block.startswith("# "):
            parts.append("<h1>" + escape(block[2:]) + "</h1>")
        elif re.match(r"\d+\. ", block):
            lines = block.splitlines()
            start = int(lines[0].split(".", 1)[0])
            parts.append(f'<ol start="{start}">' + "".join(
                "<li>" + escape(line.split(". ", 1)[1]) + "</li>" for line in lines
            ) + "</ol>")
        else:
            parts.append("<p>" + escape(" ".join(block.splitlines()).replace("**", "")) + "</p>")
    return HTMLResponse("<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Feature audit</title><style>body{font:16px/1.6 system-ui;background:#0b1220;"
        "color:#f1f5f9;max-width:850px;margin:auto;padding:24px}a{color:#75e6c4}"
        "li{padding:3px}h2{margin-top:30px}</style><a href='/'>Back to dashboard</a>"
        + "".join(parts) + "</html>")


class PersonalSale(BaseModel):
    brand: str = Field(max_length=80)
    model: str = Field(max_length=120)
    category: str = Field(max_length=80)
    condition: str = Field(max_length=80)
    title: str = Field(max_length=250)
    sale_price: float = Field(gt=0, le=1000000, allow_inf_nan=False)
    sold_at: str = Field(max_length=40)
    evidence_url: str = Field(max_length=1000)


class PersonalCosts(BaseModel):
    fee: float = Field(ge=0, le=100, allow_inf_nan=False)
    post: float = Field(ge=0, le=100000, allow_inf_nan=False)
    pack: float = Field(ge=0, le=100000, allow_inf_nan=False)
    repair: float = Field(ge=0, le=100000, allow_inf_nan=False)
    returns: float = Field(ge=0, le=100000, allow_inf_nan=False)
    target: float = Field(ge=0, le=100000, allow_inf_nan=False)
    roi: float = Field(ge=0, le=100000, allow_inf_nan=False)


class PersonalResearchInput(BaseModel):
    sales: list[PersonalSale] = Field(max_length=1000)
    costs: PersonalCosts


_assessment_calls = deque()


def _limit_assessments(limit=20, window=60):
    """The Discover page calls this without a token, so cap how often it can run."""
    now = time.monotonic()
    while _assessment_calls and now - _assessment_calls[0] >= window:
        _assessment_calls.popleft()
    if len(_assessment_calls) >= limit:
        raise HTTPException(status_code=429, detail="Too many requests. Try again in a minute.")
    _assessment_calls.append(now)


@app.post("/api/personal-assessments")
def personal_assessments_api(data: PersonalResearchInput):
    """Calculate personal scenarios without recording them as verified sales."""
    _limit_assessments()
    return {"assessments": personal_assessments(
        build_opportunities(), [s.model_dump() for s in data.sales], data.costs.model_dump()
    )}


@app.get("/listings", response_class=HTMLResponse)
def dashboard(view: str = "all"):

    screening = {}
    opportunities = build_opportunities(screening)
    status = get_scanner_status()
    sold_status = collection_status()
    freshness = freshness_summary()
    email_status = email_alert_status()
    last_run = sold_status.get("last_run") or {}
    last_run_text = (
        escape(f" · Last run: {last_run['status']}" + (f" ({last_run['reason']})" if last_run.get("reason") else ""))
        if last_run else ""
    )
    display_rules = saved_rules() or BuyingRules()

    real_count = sum(
        1 for r in opportunities if not r["item"]["is_demo"]
    )

    demo_count = len(opportunities) - real_count
    alerts = opportunity_alerts(opportunities)
    top_bargains = sorted((row for row in opportunities if not row["item"]["is_demo"]
                           and row["score"]["eligible"]), key=opportunity_rank, reverse=True)[:10]
    alert_items = []
    for row in top_bargains:
        item = row["item"]
        title = escape(item["title"] or "")
        link = item["listing_url"] or ""
        if link.startswith(("https://www.ebay.", "https://ebay.")):
            title = f'<a href="{escape(link, quote=True)}">{title}</a>'
        alert_items.append(f'<li>{title} · estimated profit £{row["profit"]["net_profit"]:.2f}'
                           f' · ROI {row["profit"]["roi"]:.1f}%</li>')
    alert_list = "<ul>" + "".join(alert_items) + "</ul>" if alert_items else ""

    scored = [r for r in opportunities if r["profit"]]

    eligible_count = sum(
        1 for r in opportunities
        if not r["item"]["is_demo"] and r["score"]["eligible"]
    )
    review_count = sum(
        1 for r in opportunities
        if not r["item"]["is_demo"] and r["score"]["rating"] == "REVIEW"
    )
    awaiting = sum(
        1 for r in opportunities
        if not r["item"]["is_demo"] and r["resale"] is None
    )
    # Only count profit on candidates that pass the evidence, recency,
    # condition-risk and budget gates. REVIEW estimates are not buy signals.
    estimated_profit = sum(
        r["profit"]["net_profit"]
        for r in opportunities
        if not r["item"]["is_demo"] and r["score"]["eligible"] and r["profit"]
    )

    table_rows = []

    views = {"all": lambda row: True,
             "buy": lambda row: not row["item"]["is_demo"] and row["score"]["eligible"],
             "review": lambda row: not row["item"]["is_demo"] and row["score"]["rating"] == "REVIEW",
             "identified": lambda row: not row["item"]["is_demo"] and bool(row["identity"]["brand"] and row["identity"]["model"]),
             "waiting": lambda row: not row["item"]["is_demo"] and row["resale"] is None}
    if view not in views:
        view = "all"
    visible = [row for row in opportunities if views[view](row)]
    display_opportunities = sorted(
        visible,
        key=opportunity_rank,
        reverse=True
    )[:50]

    for row in display_opportunities:

        item = row["item"]
        valuation = row["valuation"]
        profit = row["profit"]
        condition = row["condition"]
        score = row["score"]

        resale = (
            f"£{row['resale']:.2f}"
            if row["resale"] is not None
            else "No verified valuation"
        )

        buy = float(item["purchase_price"] or 0)

        net = (
            f"£{profit['net_profit']:.2f}"
            if profit
            else "—"
        )

        roi = (
            f"{profit['roi']:.1f}%"
            if profit
            else "—"
        )

        maximum = (
            f"£{row['maximum_buy']:.2f}"
            if row["maximum_buy"] is not None
            else "—"
        )

        evidence = (
            "DEMO DATA"
            if item["is_demo"]
            else (
                f"{valuation.get('sales_count')} verified sales · "
                f"{valuation.get('freshness')}"
                if valuation.get("valuation_available")
                else "No verified sold data"
            )
        )

        risk = condition["risk_level"]
        reasons = "; ".join(score["reasons"])

        listing_link = item.get("listing_url") or ""
        listing_cell = (
            f'<a href="{escape(listing_link, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{escape(item["title"] or "")}</a>'
            if listing_link.startswith(("https://www.ebay.", "https://ebay."))
            else escape(item["title"] or "")
        )
        table_rows.append(
            "<tr>"
            f"<td>{listing_cell}"
            f"<small>{escape(item['marketplace'] or '')}</small>"
            f"<small>Last seen: {escape(str(item['last_seen_at'] or 'Unknown'))}</small>"
            f"<small><a href='/workspace?listing={item['id']}'>Watch listing</a></small></td>"
            f"<td>{escape(item['category'] or row['identity']['category'] or '')}</td>"
            f"<td>£{buy:.2f}</td>"
            f"<td>{resale}<small>{escape(evidence)}</small></td>"
            f"<td>{net}</td>"
            f"<td>{roi}</td>"
            f"<td>{maximum}</td>"
            f"<td>{score['score']:.0f}/100 · {escape(score['rating'])}"
            f"<small>{escape(reasons)}</small></td>"
            f"<td>{escape(risk)}"
            f"<small>{escape('; '.join(condition['risk_flags']) or 'No title/condition flags')}</small></td>"
            "</tr>"
        )

    if not table_rows:
        table_rows.append(
            '<tr><td colspan="9">No listings yet. '
            'Configure eBay API credentials to begin discovery.</td></tr>'
        )

    if not status["configured"]:
        scanner_message = (
            "Scanner waiting for eBay API credentials. "
            "No live listings are being collected."
        )

    elif status["last_error"]:
        scanner_message = f"Scanner error: {status['last_error']}"

    else:
        scanner_message = (
            f"eBay scanner configured · last scan screened "
            f"{status['last_results_received']} results across "
            f"{status['last_searches_succeeded']} successful searches "
            f"({status['last_searches_failed']} failed, {status['last_searches_skipped']} skipped) "
            f"and added "
            f"{status['last_added']} listings · target buy price "
            f"£{status['min_price']:.0f}–£{status['max_price']:.0f}."
        )
        if status["last_partial_error"]:
            scanner_message += f" Partial search failures: {status['last_partial_error']}"

    html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Resale Intelligence</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#101827;color:#f8fafc;font:14px Arial,sans-serif}}
a{{color:#fde68a}}a:visited{{color:#fcd34d}}a:hover{{color:#ffffff}}
header{{background:#172338;padding:24px 32px;font-size:24px;font-weight:bold}}
main{{padding:28px 32px}}
.notice{{background:#493b19;color:#ffe39a;padding:14px 16px;border-radius:8px;margin-bottom:16px}}
.cards{{display:grid;grid-template-columns:repeat(4,minmax(150px,1fr));gap:16px;margin:22px 0 30px}}
.card{{background:#1e293b;padding:20px;border-radius:9px}}
.card h3{{color:#aab4c2;font-size:12px;margin:0 0 12px}}
.value{{font-size:27px;font-weight:bold}}
.table-wrap{{overflow-x:auto;background:#1e293b;border-radius:9px}}
table{{width:100%;border-collapse:collapse;min-width:1050px}}
th,td{{padding:13px;text-align:left;border-bottom:1px solid #374151;vertical-align:top}}
th{{color:#aab4c2;font-size:12px}}
td small{{display:block;color:#9ca3af;margin-top:5px;max-width:260px;line-height:1.35}}
.sub{{color:#9ca3af;margin:0 0 15px}}
.foot{{color:#9ca3af;margin-top:20px;line-height:1.5}}
@media(max-width:800px){{main{{padding:18px}}.cards{{grid-template-columns:repeat(2,1fr)}}}}
@media(max-width:480px){{.cards{{grid-template-columns:1fr}}}}
</style>
</head>
<body>
<header>RESALE INTELLIGENCE</header>
<main>
<p><a href="/workspace">Buying workspace</a> · <a href="/bargains">Top bargains</a> · <a href="/manual-evaluator">Manual bargain evaluator</a></p>
<div class="notice">{escape(scanner_message)}</div>
<p class="sub">Listings not seen in the last {FRESHNESS_HOURS} hours are excluded. Search absence does not confirm an item has ended.</p>
<p class="sub">{freshness["recent"]} recently seen · {freshness["unconfirmed_or_stale"]} unconfirmed or stale.</p>
<div class="notice">
{("No listings currently qualify as verified BUY candidates. The app is keeping them out of the buy list until matching completed-sale evidence is strong enough." if eligible_count == 0 else f"{eligible_count} listing(s) currently pass the BUY checks.")}
Sold-price evidence is separate from active asking prices; do not treat an asking price as a completed sale.
</div>
<h2>Overview</h2>
<div class="cards">
<div class="card"><h3>Screened live listings</h3><div class="value">{real_count}</div></div>
<div class="card"><h3>Verified BUY candidates</h3><div class="value">{eligible_count}</div></div>
<div class="card"><h3>Need manual review</h3><div class="value">{review_count}</div></div>
<div class="card"><h3>Awaiting sold evidence</h3><div class="value">{awaiting}</div></div>
<div class="card"><h3>Verified candidate profit</h3><div class="value">£{estimated_profit:.2f}</div></div>
</div>
<h2>Top 10 bargains</h2>
<p><a href="/bargains">Open detailed bargain shortlist</a></p>
<p class="sub">{len(alerts)} strong alerts. Eligible listings are ranked by estimated net profit, then ROI.</p>
{alert_list}
{('<p>No listings currently pass the BUY checks.</p>' if not top_bargains else '')}
<h2>Opportunity assessment</h2>
<p><a href="/evidence">Research sold-price evidence</a> · <a href="/research">Category performance and eBay Product Research</a></p>
<p class="sub">Automatic sold collection · {"Enabled" if sold_status["enabled"] and sold_status["provider_configured"] else "Not active"}{last_run_text}
· <a href="/api/sold-collection/status">Collection status</a></p>
<p class="sub">Email alerts · {"Enabled" if email_status["enabled"] and email_status["configured"] else "Not active"}
· <a href="/api/email-alerts/status">Email status</a></p>
<p class="sub">{screening.get('excluded', 0)} accessory or component listings excluded from the shortlist.</p>
<p class="sub">{screening.get('outside_focus', 0)} identified listings outside the focused model list held for review; {screening.get('excluded_condition', 0)} high-risk condition listings excluded.</p>
<nav aria-label="Opportunity filters">
<a href="/?view=all">All</a> · <a href="/?view=buy">BUY</a> ·
<a href="/?view=review">Review</a> · <a href="/?view=identified">Identified models</a> ·
<a href="/?view=waiting">Awaiting evidence</a>
</nav>
<p class="sub">
BUY means the listing passes the app's current profit, ROI, comparable-sales,
recency, condition-risk and £15–£80 budget checks. REVIEW is not a buy signal.
</p>
<p class="sub">
Showing up to 50 of {len(visible)} matching listings, ranked with verified BUY candidates first,
then evidence-backed REVIEW listings, then listings awaiting sold data.
Target buy price: £{display_rules.min_buy:g}–£{display_rules.max_buy:g} · Minimum net profit: £{display_rules.min_profit:g} · Minimum ROI: {display_rules.min_roi:g}%.
</p>
<div class="table-wrap">
<table>
<thead>
<tr>
<th>Listing (open)</th><th>Category</th><th>Buy price</th>
<th>Resale estimate / evidence</th><th>Net profit</th>
<th>ROI</th><th>Maximum buy</th>
<th>Score</th><th>Risk</th>
</tr>
</thead>
<tbody>
{''.join(table_rows)}
</tbody>
</table>
</div>
<div class="foot">
Resale Intelligence is an opportunity-screening tool. Verify item condition,
sold-price evidence, fees and postage before purchasing. Admin sale import/export and sold-comparable sync require RESALE_ADMIN_TOKEN. When provider results are displayed, attribution is provided as <a href="https://www.soldcomps.io" rel="follow">Sold data by SoldComps.io</a>. Demo records are
fictional and are excluded from live opportunity counts and recommendations.
</div>
</main>
</body>
</html>"""
    return HTMLResponse(content=html)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
