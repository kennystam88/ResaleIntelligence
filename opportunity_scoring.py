"""Transparent heuristic ranking; score is a ranking aid, not probability of profit."""


def score_opportunity(profit_result, valuation=None, identity=None, condition=None,
                      buy_min=15, buy_max=80):
    valuation = valuation or {}
    identity = identity or {}
    condition = condition or {}
    if not profit_result:
        return {"score": 0, "rating": "UNRATED", "reasons": ["No resale estimate available."], "eligible": False}

    profit = float(profit_result["net_profit"])
    roi = float(profit_result["roi"])
    score = 0.0
    reasons = []
    minimum_profit = float(profit_result.get("minimum_profit", 10))
    minimum_roi = float(profit_result.get("minimum_roi", 20))
    if profit >= minimum_profit:
        score += min(30, 15 + (profit - minimum_profit) * 0.5)
        reasons.append("Meets minimum profit target")
    else:
        reasons.append(f"Below £{minimum_profit:g} minimum profit")
    if roi >= minimum_roi:
        score += min(25, 15 + (roi - minimum_roi) * 0.25)
        reasons.append("Meets minimum ROI target")
    else:
        reasons.append(f"Below {minimum_roi:g}% minimum ROI")
    confidence = float(valuation.get("confidence_score", 0) or 0)
    score += confidence * 0.25
    if valuation.get("valuation_available"):
        reasons.append(f"Valuation based on {valuation.get('sales_count', 0)} verified sales")
    else:
        reasons.append("No verified completed-sale valuation")
    identity_confidence = float(identity.get("confidence", 0) or 0)
    score += identity_confidence * 10
    risk = condition.get("risk_level", "Unknown")
    score -= {"Low": 0, "Medium": 8, "High": 22}.get(risk, 10)
    buy = float(profit_result.get("purchase_price", 0))
    in_budget = buy_min <= buy <= buy_max
    if in_budget:
        score += 5
        reasons.append("Within target purchase budget")
    else:
        reasons.append(f"Outside target £{buy_min:.0f}–£{buy_max:.0f} purchase budget")
    standalone_item = identity.get("is_resale_item", True)
    if not standalone_item:
        reasons.append("Rejected: listing is packaging, an accessory or a replacement part")
    sales_count = int(valuation.get("sales_count", 0) or 0)
    recent_sales_count = int(valuation.get("recent_sales_count", 0) or 0)
    freshness = valuation.get("freshness", "unknown")
    confidence_adequate = confidence >= 70 and sales_count >= 4
    recency_adequate = freshness == "recent" and recent_sales_count >= 3
    if valuation.get("valuation_available") and not confidence_adequate:
        reasons.append("Insufficient evidence for a buy recommendation: require at least 4 comparable sales and 70 confidence")
    if valuation.get("valuation_available") and not recency_adequate:
        reasons.append("Insufficient recent evidence for a buy recommendation: require at least 3 completed sales within the last 90 days")
    eligible = (profit_result.get("recommended", False) and valuation.get("valuation_available", False)
                and confidence_adequate and recency_adequate and in_budget
                and risk != "High" and standalone_item)
    score = round(max(0, min(100, score)), 1)
    rating = "PASS" if not standalone_item else ("STRONG" if eligible and score >= 75 else ("REVIEW" if score >= 45 else "PASS"))
    return {"score": score, "rating": rating, "reasons": reasons, "eligible": eligible}
