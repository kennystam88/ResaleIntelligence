"""Calculate personal scenarios with the app's existing valuation and scoring rules.

Reviewed records are supplied for this calculation only and are never stored as
server-verified sales.
"""
import re
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import urlsplit

from market_valuation import _calculate_valuation, parse_sale_date
from opportunity_scoring import score_opportunity
from product_matching import extract_storage_capacity, has_storage_capacity
from profit_calculator import calculate_max_purchase_price, calculate_profit


def _normal(value):
    return " ".join(str(value or "").casefold().split())


def _configuration(title):
    text = _normal(title)
    if re.search(r"\b(?:body only|bare tool|tool only|no battery)\b", text):
        return "bare"
    if re.search(r"\b(?:with battery|with batteries|with charger|battery included|full kit)\b", text):
        return "kit"
    return "unspecified"


def _capacity(title):
    value = extract_storage_capacity(title)
    return -1 if value is None and has_storage_capacity(title) else value


def _group(row):
    return tuple(_normal(row.get(k)) for k in ("brand", "model", "category", "condition")) + (
        _capacity(row.get("title")), _configuration(row.get("title")),
    )


def _source_key(value):
    try:
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname:
            return ""
        item = re.search(r"/itm/(?:[^/]+/)?(\d+)", url.path, re.I)
        if item and re.search(r"(^|\.)ebay\.(co\.uk|com)$", url.hostname, re.I):
            return "ebay:" + item.group(1)
        return url.hostname.casefold() + url.path
    except ValueError:
        return ""


def personal_assessments(rows, sales, costs, now=None):
    now = now or datetime.now(timezone.utc)
    by_group = defaultdict(list)
    seen = set()
    for sale in sales:
        date = parse_sale_date(sale.get("sold_at"))
        source = _source_key(sale.get("evidence_url", ""))
        if not date or date > now or not source or source in seen or sale.get("sale_price", 0) <= 0:
            continue
        if re.search(r"\b(?:incomplete|missing figures|no figures|no box or figures)\b", _normal(sale.get("title"))):
            continue
        group = _group(sale)
        if group[4] == -1 or not all(group[:4]):
            continue
        seen.add(source)
        by_group[group].append(sale)

    results = {}
    for row in rows:
        item = row["item"]
        if item["is_demo"]:
            continue
        group = _group(item)
        if group[4] == -1 or not all(group[:4]) or not by_group.get(group):
            continue
        product = {k: item[k] for k in ("brand", "model", "category")}
        comparable = [{"title": s["title"], "sale_price": s["sale_price"],
                       "condition": s["condition"], "sold_at": s["sold_at"]} for s in by_group[group]]
        valuation = _calculate_valuation(item["product_id"], product, comparable, item["condition"], group[4])
        estimate = valuation.get("median_price") or valuation.get("provisional_price")
        if estimate is None:
            continue
        if row.get("shipping_unknown"):
            results[str(item["id"])] = {
                "count": valuation.get("sales_count", 0),
                "recent": valuation.get("recent_sales_count", 0),
                "estimate": estimate,
                "profit": None,
                "roi": None,
                "maxBuy": None,
                "sufficient": False,
                "candidate": False,
                "score": 0,
                "shipping_unknown": True,
            }
            continue
        pricing = dict(selling_fee_rate=costs["fee"] / 100, postage_cost=costs["post"],
                       packaging_cost=costs["pack"], repair_cost=costs["repair"],
                       return_allowance=costs["returns"])
        profit = calculate_profit(item["purchase_price"], estimate, minimum_profit=costs["target"],
                                  minimum_roi=costs["roi"], **pricing)
        maximum = calculate_max_purchase_price(estimate, target_profit=costs["target"],
                                               minimum_roi=costs["roi"], **pricing)
        score = score_opportunity(profit, valuation, row["identity"], row["condition"],
                                  buy_min=0, buy_max=float("inf"))
        incomplete = re.search(r"\b(?:incomplete|missing figures|no figures|no box or figures)\b",
                               _normal(item["title"]))
        results[str(item["id"])] = {
            "count": valuation.get("sales_count", 0),
            "recent": valuation.get("recent_sales_count", 0),
            "estimate": estimate, "profit": profit["net_profit"], "roi": profit["roi"],
            "maxBuy": maximum, "sufficient": bool(valuation.get("valuation_available")
                and valuation.get("sales_count", 0) >= 4 and valuation.get("recent_sales_count", 0) >= 3),
            "candidate": bool(score["eligible"] and not incomplete), "score": score["score"],
        }
    return results
