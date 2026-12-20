"""Decision support for observed listings, evidence and the owner's stock."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from itertools import combinations
import re
from statistics import median

from database import get_connection
from studio_insights import parse_day, hours_until

SPELLINGS = {
    "dewalt": ("de wal t", "dewalt"), "makita": ("makitta",), "bosch": ("bosh",),
    "dyson": ("dison",), "nintendo": ("nintedo",), "playstation": ("play station", "playstion"),
    "canon": ("cannon",), "fujifilm": ("fuji film",), "iphone": ("i phone", "iphon"),
    "samsung": ("samsong",), "milwaukee": ("milwaukie",), "headphones": ("head phones",),
}


def spelling_variants(terms):
    result = []
    for term in terms:
        for word, variants in SPELLINGS.items():
            if re.search(r"\b" + re.escape(word) + r"\b", term, re.I):
                for variant in variants:
                    candidate = re.sub(r"\b" + re.escape(word) + r"\b", variant, term, flags=re.I)
                    if candidate.casefold() != term.casefold() and candidate.casefold() not in {x.casefold() for x in result}:
                        result.append(candidate)
    return result


def listing_clues(title, category=None):
    text = title.casefold()
    flags = []
    if re.search(r"\b(bundle|job lot|lot of|pair of|collection of|set of|bulk)\b", text):
        flags.append("Possible bundle")
    if re.search(r"\b(clearance|job lot|stock lot|end of line)\b", text):
        flags.append("Clearance wording")
    if re.search(r"\b(untested|spares|repair|faulty|as seen|for parts)\b", text):
        flags.append("Condition needs checking")
    if category in ("Phones and Tablets", "Computers", "Games Consoles") and not re.search(r"\b\d+\s*(gb|tb)\b", text):
        flags.append("Confirm storage or specification")
    return flags


def evidence_details(product_id):
    with closing(get_connection()) as db:
        product = db.execute("SELECT id, brand, model, category FROM products WHERE id=?", (product_id,)).fetchone()
        rows = db.execute("""SELECT id, title, marketplace, sale_price, postage_price, condition,
            sold_at, listing_url, data_source, verified FROM completed_sales
            WHERE product_id=? ORDER BY sold_at DESC, id DESC LIMIT 200""", (product_id,)).fetchall()
    return {"product": dict(product) if product else None, "sales": [dict(r) for r in rows]}


def enrich_opportunities(rows, workspace):
    with closing(get_connection()) as db:
        history = db.execute("""SELECT id, title, seller_label FROM listings
            WHERE COALESCE(is_demo,0)=0 AND seller_label IS NOT NULL AND seller_label<>''""").fetchall()
    relists = Counter((r["seller_label"].casefold(), re.sub(r"\W+", " ", r["title"].casefold()).strip()) for r in history)
    inbox = {i["listing_id"]: i for i in workspace.get("inbox", [])}
    by_category = defaultdict(list)
    for row in rows:
        if not row.get("demo") and row.get("net_profit") is not None:
            by_category[row.get("category")].append(row)
    for group in by_category.values():
        group.sort(key=lambda r: r["net_profit"], reverse=True)
    for row in rows:
        valuation, insight = row.get("valuation") or {}, row.get("insight") or {}
        confidence = float(valuation.get("confidence_score") or 0)
        profit = row.get("net_profit")
        resale = row.get("resale_estimate")
        price = float(row.get("purchase_price") or 0)
        discount = round((resale-price)/resale*100, 1) if resale and resale > 0 else None
        flags = listing_clues(row.get("title", ""), row.get("category"))
        seller = str(row.get("seller") or "").casefold()
        normal = re.sub(r"\W+", " ", row.get("title", "").casefold()).strip()
        count = relists[(seller, normal)] if seller else 0
        if count > 1:
            flags.append("Similar title observed from this seller")
        age_hours = hours_until(row.get("listing_created_at"))
        undervalued = bool(row.get("eligible") and discount is not None and discount >= 20 and confidence >= 70)
        overlooked = bool(undervalued and (count > 1 or (age_hours is not None and age_hours <= -168)))
        risk_profit = round(profit * confidence/100, 2) if profit is not None and profit > 0 else profit
        days = (insight.get("time_to_sell") or {}).get("days")
        per_day = round(risk_profit/max(days, 1), 2) if days is not None and risk_profit is not None else None
        low = valuation.get("minimum_price")
        rate = workspace.get("rules", {}).get("fee_rate", .135)
        fixed = sum(float(workspace.get("rules", {}).get(k, default)) for k, default in
                    (("postage", 4.5), ("packaging", .5), ("repairs", 0), ("returns", 0)))
        downside = round(low*(1-rate)-price-fixed, 2) if low is not None else None
        opening = round(price*.9, 2)
        maximum = row.get("maximum_buy")
        if maximum is not None:
            opening = min(opening, maximum)
        alternatives = [r["listing_id"] for r in by_category.get(row.get("category"), [])
                        if r.get("product_id") != row.get("product_id") and r.get("listing_id") != row["listing_id"]][:3]
        state = inbox.get(row["listing_id"], {})
        reasons = list(row.get("reasons") or [])
        if discount is not None:
            reasons.append(f"Buying price is {discount:g}% below estimated resale before costs")
        if risk_profit is not None:
            reasons.append("Risk-adjusted profit weights positive profit by evidence confidence")
        row["lab"] = {"discount_pct": discount, "risk_adjusted_profit": risk_profit, "profit_per_day": per_day,
                      "undervalued": undervalued, "overlooked": overlooked,
                      "listing_age_days": round(-age_hours/24, 1) if age_hours is not None and age_hours <= 0 else None,
                      "downside_profit": downside, "opening_offer": opening, "flags": flags,
                      "possible_relist": count > 1, "alternatives": alternatives,
                      "inbox_status": state.get("status", "new"), "note": state.get("note", ""),
                      "explanation": reasons}


def budget_plan(rows, budget):
    candidates = [r for r in rows if r.get("eligible") and not r.get("demo")
                  and r.get("lab", {}).get("risk_adjusted_profit", 0) and r["purchase_price"] <= budget]
    candidates.sort(key=lambda r: r["lab"]["risk_adjusted_profit"], reverse=True)
    best, value = [], 0
    for size in range(1, 4):
        for group in combinations(candidates[:20], size):
            cost = sum(r["purchase_price"] for r in group)
            score = sum(r["lab"]["risk_adjusted_profit"] for r in group)
            if cost <= budget and score > value:
                best, value = list(group), score
    return {"listing_ids": [r["listing_id"] for r in best], "cost": round(sum(r["purchase_price"] for r in best), 2),
            "risk_adjusted_profit": round(value, 2), "remaining": round(budget-sum(r["purchase_price"] for r in best), 2)}


def inventory_checks(workspace):
    purchases = workspace.get("purchases", [])
    refs = Counter(p.get("stock_ref") for p in purchases if p.get("stock_ref"))
    titles = Counter(p.get("title", "").casefold().strip() for p in purchases if p.get("sale_price") is None)
    issues, capital = [], defaultdict(float)
    for i, p in enumerate(purchases):
        ref = p.get("stock_ref") or f"Item {i+1}"
        if not p.get("stock_ref"):
            issues.append(f"{ref}: missing stock reference")
        elif refs[p["stock_ref"]] > 1:
            issues.append(f"{ref}: duplicate stock reference")
        if p.get("sale_price") is None and titles[p.get("title", "").casefold().strip()] > 1:
            issues.append(f"{ref}: similar unsold title, check quantity")
        if p.get("sale_price") is not None and not p.get("returned") and not p.get("sold_at"):
            issues.append(f"{ref}: sold date missing")
        if p.get("sale_price") is None or p.get("returned"):
            cat = p.get("category") or "Unclassified"
            capital[cat] += sum(float(p.get(k) or 0) for k in ("purchase_price", "fees", "postage", "other_costs", "return_cost"))
    total = sum(capital.values())
    return {"issues": issues, "capital_by_category": {c: {"amount": round(v, 2), "share": round(v/total*100, 1) if total else 0}
                                                     for c, v in capital.items()}}


def weekly_review(workspace, today=None):
    today = today or datetime.now(timezone.utc).date()
    start = today - timedelta(days=6)
    purchases = [p for p in workspace.get("purchases", []) if not p.get("returned")
                 and p.get("sale_price") is not None and parse_day(p.get("sold_at"))
                 and start <= parse_day(p["sold_at"]) <= today]
    profit = sum(float(p["sale_price"])-sum(float(p.get(k) or 0) for k in
                 ("purchase_price", "fees", "postage", "other_costs", "return_cost")) for p in purchases)
    decisions = [d for d in workspace.get("decisions", []) if parse_day(d.get("decided_at"))
                 and start <= parse_day(d["decided_at"]) <= today]
    skipped = [d for d in decisions if d["outcome"] == "skip" and d.get("predicted_profit") is not None]
    return {"start": start.isoformat(), "end": today.isoformat(), "sales": len(purchases),
            "profit": round(profit, 2), "decisions": len(decisions), "skipped": len(skipped),
            "skipped_estimates": round(sum(d["predicted_profit"] for d in skipped), 2)}
