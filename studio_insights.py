"""Business analytics based on observed sales and the owner's inventory."""
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
from statistics import median

from database import get_connection
from profit_calculator import calculate_profit


def parse_day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def market_snapshot(today=None, excluded_sale_ids=(), approved_sale_ids=()):
    today = today or datetime.now(timezone.utc).date()
    cutoff = today - timedelta(days=90)
    with closing(get_connection()) as db:
        sales = db.execute("""SELECT s.id, s.product_id, s.sale_price, s.sold_at, s.verified, p.category
            FROM completed_sales s JOIN products p ON p.id=s.product_id
            WHERE s.sale_price>0 AND s.sold_at IS NOT NULL""").fetchall()
        listings = db.execute("""SELECT product_id, COUNT(*) AS n FROM listings
            WHERE listing_status='active' AND COALESCE(is_demo,0)=0
            GROUP BY product_id""").fetchall()
    products = {}
    months = defaultdict(list)
    for sale in sales:
        if sale["id"] in excluded_sale_ids or not (sale["verified"] or sale["id"] in approved_sale_ids):
            continue
        day = parse_day(sale["sold_at"])
        if not day or day > today:
            continue
        p = products.setdefault(str(sale["product_id"]), {"recent_sales": 0, "months": {}})
        if day >= cutoff:
            p["recent_sales"] += 1
        month = day.strftime("%Y-%m")
        p["months"].setdefault(month, []).append(float(sale["sale_price"]))
        months[(sale["category"] or "Unclassified", month)].append(float(sale["sale_price"]))
    for p in products.values():
        p["months"] = [{"month": m, "sales": len(v), "median": round(median(v), 2)}
                       for m, v in sorted(p["months"].items())]
    for row in listings:
        p = products.setdefault(str(row["product_id"]), {"recent_sales": 0, "months": []})
        p["active_listings"] = row["n"]
    categories = [{"category": c, "month": m, "sales": len(v), "median": round(median(v), 2)}
                  for (c, m), v in sorted(months.items())]
    return {"products": products, "category_months": categories, "as_of": today.isoformat()}


def inventory_report(workspace, today=None):
    today = today or datetime.now(timezone.utc).date()
    settings = workspace.get("studio_settings", {})
    review_days = settings.get("stock_review_days", 30)
    rows, monthly, categories = [], {}, {}
    capital = realised = expenses = 0.0
    durations, errors = [], []
    for index, p in enumerate(workspace.get("purchases", [])):
        bought, sold = parse_day(p.get("bought_at")), parse_day(p.get("sold_at"))
        cost = sum(float(p.get(k) or 0) for k in ("purchase_price", "fees", "postage", "other_costs", "return_cost"))
        expenses += cost - float(p.get("purchase_price") or 0)
        closed = p.get("sale_price") is not None and not p.get("returned", False)
        profit = round(float(p["sale_price"]) - cost, 2) if closed else None
        age = max(0, ((sold if closed and sold else today) - bought).days) if bought else None
        if closed:
            realised += profit
            if sold and bought and sold >= bought:
                durations.append((sold - bought).days)
            if p.get("estimated_profit") is not None:
                errors.append(profit - float(p["estimated_profit"]))
            if sold:
                m = sold.strftime("%Y-%m")
                monthly[m] = round(monthly.get(m, 0) + profit, 2)
        else:
            capital += cost
        cat = p.get("category") or "Unclassified"
        bucket = categories.setdefault(cat, {"purchases": 0, "sold": 0, "profit": 0})
        bucket["purchases"] += 1
        if closed:
            bucket["sold"] += 1
            bucket["profit"] = round(bucket["profit"] + profit, 2)
        rows.append({"index": index, "closed": closed, "profit": profit, "age_days": age,
                     "review": not closed and age is not None and age >= review_days})
    return {"items": rows, "capital_tied_up": round(capital, 2), "realised_profit": round(realised, 2),
            "expenses": round(expenses, 2), "monthly": monthly, "categories": categories,
            "median_days_to_sell": round(median(durations), 1) if len(durations) >= 3 else None,
            "duration_samples": len(durations), "forecast_samples": len(errors),
            "mean_absolute_error": round(sum(abs(e) for e in errors)/len(errors), 2) if errors else None,
            "budget_remaining": round(float(settings.get("budget", 250)) - capital, 2)}


def category_durations(workspace):
    durations = defaultdict(list)
    for p in workspace.get("purchases", []):
        bought, sold = parse_day(p.get("bought_at")), parse_day(p.get("sold_at"))
        if p.get("sale_price") is not None and not p.get("returned") and bought and sold and sold >= bought:
            durations[p.get("category")].append((sold - bought).days)
    return {c: {"days": round(median(v), 1), "samples": len(v)} for c, v in durations.items() if len(v) >= 3}


def search_performance(workspace):
    searches = workspace.get("searches", [])
    if not searches:
        return {}
    with closing(get_connection()) as db:
        rows = db.execute("""SELECT title, listing_status FROM listings
            WHERE COALESCE(is_demo,0)=0""").fetchall()
    decisions = workspace.get("decisions", [])
    result = {}
    for search in searches:
        term = search["term"].casefold()
        matches = [r for r in rows if term in r["title"].casefold()]
        choices = [d for d in decisions if term in d["title"].casefold()]
        result[search["term"]] = {"observed": len(matches),
            "active": sum(r["listing_status"] == "active" for r in matches),
            "buy_decisions": sum(d["outcome"] == "buy" for d in choices),
            "skip_decisions": sum(d["outcome"] == "skip" for d in choices)}
    return result


def hours_until(value, now=None):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return round((dt - (now or datetime.now(timezone.utc))).total_seconds() / 3600, 1)
    except (TypeError, ValueError):
        return None


def listing_insight(row, workspace, market):
    valuation = row.get("valuation") or {}
    profit = row.get("net_profit")
    evidence = int(valuation.get("sales_count") or 0)
    confidence = float(valuation.get("confidence_score") or 0)
    if row.get("demo"):
        confidence = 0
    risk = "High" if evidence < 4 or confidence < 70 else ("Medium" if confidence < 85 else "Lower")
    recommendation = "Buy" if row.get("eligible") and risk == "Lower" else (
        "Consider" if row.get("eligible") else "Skip" if row.get("rating") == "PASS" else "Consider")
    product = market["products"].get(str(row.get("product_id")), {})
    active, recent = product.get("active_listings", 0), product.get("recent_sales", 0)
    ratio = round(active / recent, 2) if recent else None
    settings = workspace.get("studio_settings", {})
    decisions = workspace.get("decisions", [])
    decision = next((d for d in reversed(decisions) if d["listing_id"] == row["listing_id"]), None)
    target = next((s for s in workspace.get("searches", []) if s.get("enabled", True)
                   and s.get("target_price") is not None and s["term"].casefold() in row["title"].casefold()
                   and row["purchase_price"] <= s["target_price"]), None)
    alert_categories = settings.get("alert_categories", [])
    alert = bool(settings.get("alert_enabled") and (not alert_categories or row.get("category") in alert_categories)
                 and row.get("eligible") and profit is not None
                 and profit >= settings.get("minimum_alert_profit", 20))
    rules = workspace.get("rules", {})
    resale = row.get("resale_estimate")
    break_even = None
    if resale is not None and rules.get("fee_rate", .135) < 1:
        break_even = round((row["purchase_price"] + sum(float(rules.get(k, 0)) for k in
            ("postage", "packaging", "repairs", "returns")) + float(settings.get("travel", 0)))
            / (1 - rules.get("fee_rate", .135)), 2)
    try:
        options = json.loads(row.get("buying_options") or "[]")
    except (ValueError, TypeError):
        options = []
    return {"confidence": confidence, "risk": risk, "recommendation": recommendation,
            "evidence_count": evidence, "break_even": break_even, "active_listings": active,
            "recent_sales": recent, "saturation_ratio": ratio, "months": product.get("months", []),
            "decision": decision, "alert": alert, "target_hit": target["term"] if target else None,
            "time_to_sell": market.get("durations", {}).get(row.get("category")),
            "hours_remaining": hours_until(row.get("ends_at")) if "AUCTION" in options else None,
            "newly_seen": (lambda h: h is not None and -24 <= h <= 0)(hours_until(row.get("first_seen_at"))),
            "within_budget": row["purchase_price"] + float(settings.get("travel", 0)) <= settings.get("budget", 250)}


def scenario_profit(buy, sell, rules, travel=0):
    return calculate_profit(buy, sell, selling_fee_rate=rules.get("fee_rate", .135),
        postage_cost=rules.get("postage", 4.5), packaging_cost=rules.get("packaging", .5),
        repair_cost=rules.get("repairs", 0), return_allowance=rules.get("returns", 0) + travel,
        minimum_profit=rules.get("min_profit", 10), minimum_roi=rules.get("min_roi", 20))
