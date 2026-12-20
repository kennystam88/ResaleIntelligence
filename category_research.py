"""Category performance and links to free eBay Product Research."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from urllib.parse import urlencode

from model_catalogue import GROUPS, MODELS, research_group


def research_url(query):
    return "https://www.ebay.co.uk/sh/research?" + urlencode({
        "marketplace": "EBAY-UK", "keywords": query, "tabName": "SOLD"
    })


# Manually observed in UK Product Research on 20 December 2026.
# These broad search summaries include accessories and variants. They are
# research context only and never count as verified comparable sales.
RESEARCH_SAMPLES = (
    {"query": "DeWalt DCD796", "average": 66.45, "sell_through": 11.74},
    {"query": "Sony WH-1000XM4", "average": 60.00, "sell_through": 21.88},
    {"query": "Canon EF 50mm STM", "average": 59.77, "sell_through": 13.29},
)


def category_performance(rows):
    groups = {name: {"category": name, "listings": 0, "valued": 0,
                     "eligible": 0, "profits": [], "rois": []} for name in GROUPS}
    for row in rows:
        item, identity = row["item"], row["identity"]
        if item.get("is_demo"):
            continue
        group = research_group(identity.get("brand"), identity.get("model"))
        if group not in groups:
            continue
        entry = groups[group]
        entry["listings"] += 1
        if row["valuation"].get("valuation_available") and row.get("profit"):
            entry["valued"] += 1
        if row["score"].get("eligible") and row.get("profit"):
            entry["eligible"] += 1
            entry["profits"].append(row["profit"]["net_profit"])
            entry["rois"].append(row["profit"]["roi"])
    result = []
    for entry in groups.values():
        profits, rois = entry.pop("profits"), entry.pop("rois")
        entry["median_net_profit"] = round(median(profits), 2) if profits else None
        entry["median_roi"] = round(median(rois), 1) if rois else None
        result.append(entry)
    return sorted(result, key=lambda x: (
        x["median_net_profit"] is None, -(x["median_net_profit"] or 0), -x["eligible"], x["category"]))


def model_research_links():
    return [{"group": group, "query": f"{brand} {model}", "url": research_url(f"{brand} {model}")}
            for brand, model, _, group in MODELS]


def prioritise_researched_terms(terms, sales, now=None):
    """Order the rotation by recent verified demand, retaining every search."""
    from market_valuation import parse_sale_date
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=90)
    counts = defaultdict(int)
    for sale in sales:
        date = parse_sale_date(sale["sold_at"])
        if date and cutoff <= date <= now:
            counts[(str(sale["brand"]).casefold(), str(sale["model"]).casefold())] += 1
    weights = {}
    for brand, model, _, _ in MODELS:
        term = model if model.lower().startswith(brand.lower() + " ") else f"{brand} {model}"
        count = counts[(brand.casefold(), model.casefold())]
        weights[term] = count
    return sorted(terms, key=lambda term: -weights.get(term, 0))
