"""Deterministic resale economics. Fee rate is configurable and provisional by default."""
import math


def calculate_profit(purchase_price, resale_price, selling_fee_rate=0.135,
                     postage_cost=4.50, packaging_cost=0.50, repair_cost=0.0,
                     return_allowance=0.0, minimum_profit=10, minimum_roi=20):
    values = (purchase_price, resale_price, selling_fee_rate, postage_cost,
              packaging_cost, repair_cost, return_allowance, minimum_profit, minimum_roi)
    if any(float(value) < 0 for value in values):
        raise ValueError("Prices, costs, fee rate and thresholds cannot be negative.")
    if selling_fee_rate > 1:
        raise ValueError("selling_fee_rate must be a decimal between 0 and 1.")
    selling_fees = resale_price * selling_fee_rate
    non_purchase_costs = selling_fees + postage_cost + packaging_cost + repair_cost + return_allowance
    net_profit = resale_price - purchase_price - non_purchase_costs
    invested_capital = purchase_price + repair_cost
    roi = (net_profit / invested_capital * 100) if invested_capital > 0 else 0.0
    recommended = net_profit >= minimum_profit and roi >= minimum_roi
    return {
        "purchase_price": round(purchase_price, 2), "resale_price": round(resale_price, 2),
        "selling_fees": round(selling_fees, 2), "selling_fee_rate": selling_fee_rate,
        "postage": round(postage_cost, 2), "packaging": round(packaging_cost, 2),
        "repairs": round(repair_cost, 2), "return_allowance": round(return_allowance, 2),
        "total_costs": round(purchase_price + non_purchase_costs, 2),
        "net_profit": round(net_profit, 2), "roi": round(roi, 2),
        "minimum_profit": minimum_profit, "minimum_roi": minimum_roi,
        "recommended": recommended,
    }


def calculate_max_purchase_price(resale_price, target_profit=10, minimum_roi=20,
                                  selling_fee_rate=0.135, postage_cost=4.50,
                                  packaging_cost=0.50, repair_cost=0.0,
                                  return_allowance=0.0):
    values = (resale_price, target_profit, minimum_roi, selling_fee_rate,
              postage_cost, packaging_cost, repair_cost, return_allowance)
    if any(float(value) < 0 for value in values) or selling_fee_rate > 1:
        raise ValueError("Invalid price, cost, threshold or fee rate.")

    # Net proceeds after all non-purchase costs, including repairs.
    available = (resale_price * (1 - selling_fee_rate) - postage_cost
                 - packaging_cost - repair_cost - return_allowance)
    profit_limit = available - target_profit

    # ROI = (available - purchase price) / (purchase price + repair cost).
    # Rearranging for purchase price avoids subtracting repair cost twice.
    roi_ratio = minimum_roi / 100
    roi_limit = (available - roi_ratio * repair_cost) / (1 + roi_ratio)

    # Round down to the nearest penny: rounding to nearest could return a
    # purchase price that narrowly fails the requested profit or ROI threshold.
    maximum = max(0.0, min(profit_limit, roi_limit))
    return math.floor(maximum * 100 + 1e-9) / 100
