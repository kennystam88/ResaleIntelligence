"""Deterministic resale economics. Fee rate is configurable and provisional by default."""
import math


def _validate(values, selling_fee_rate):
    if any(not math.isfinite(float(value)) or float(value) < 0 for value in values):
        raise ValueError("Prices, costs and thresholds must be finite and non-negative.")
    if not math.isfinite(float(selling_fee_rate)) or not 0 <= selling_fee_rate <= 1:
        raise ValueError("selling_fee_rate must be a finite decimal between 0 and 1.")


def calculate_profit(purchase_price, resale_price, selling_fee_rate=0.135,
                     postage_cost=4.50, packaging_cost=0.50, repair_cost=0.0,
                     return_allowance=0.0, minimum_profit=10, minimum_roi=20,
                     purchase_shipping_cost=0.0):
    """Calculate profit and ROI, including delivery paid to acquire the item.

    postage_cost is outbound postage to the buyer. purchase_shipping_cost is
    inbound delivery paid by the buyer to acquire the stock.
    """
    values = (purchase_price, resale_price, postage_cost, packaging_cost,
              repair_cost, return_allowance, minimum_profit, minimum_roi,
              purchase_shipping_cost)
    _validate(values, selling_fee_rate)
    selling_fees = resale_price * selling_fee_rate
    non_purchase_costs = (selling_fees + postage_cost + packaging_cost
                          + repair_cost + return_allowance + purchase_shipping_cost)
    net_profit = resale_price - purchase_price - non_purchase_costs
    invested_capital = purchase_price + purchase_shipping_cost + repair_cost
    roi = (net_profit / invested_capital * 100) if invested_capital > 0 else 0.0
    recommended = net_profit >= minimum_profit and roi >= minimum_roi
    return {
        "purchase_price": round(purchase_price, 2), "resale_price": round(resale_price, 2),
        "selling_fees": round(selling_fees, 2), "selling_fee_rate": selling_fee_rate,
        "postage": round(postage_cost, 2), "purchase_shipping": round(purchase_shipping_cost, 2),
        "packaging": round(packaging_cost, 2), "repairs": round(repair_cost, 2),
        "return_allowance": round(return_allowance, 2),
        "total_costs": round(purchase_price + non_purchase_costs, 2),
        "net_profit": round(net_profit, 2), "roi": round(roi, 2),
        "minimum_profit": minimum_profit, "minimum_roi": minimum_roi,
        "recommended": recommended,
    }


def calculate_max_purchase_price(resale_price, target_profit=10, minimum_roi=20,
                                  selling_fee_rate=0.135, postage_cost=4.50,
                                  packaging_cost=0.50, repair_cost=0.0,
                                  return_allowance=0.0, purchase_shipping_cost=0.0):
    """Return the highest item price that meets both profit and ROI hurdles."""
    values = (resale_price, target_profit, minimum_roi, postage_cost,
              packaging_cost, repair_cost, return_allowance, purchase_shipping_cost)
    _validate(values, selling_fee_rate)

    # Proceeds remaining before the item purchase price is deducted.
    available = (resale_price * (1 - selling_fee_rate) - postage_cost
                 - packaging_cost - repair_cost - return_allowance
                 - purchase_shipping_cost)
    profit_limit = available - target_profit

    # ROI denominator includes acquisition capital: item price, inbound
    # delivery and repairs. Solve net_profit / invested_capital >= ROI.
    roi_ratio = minimum_roi / 100
    acquisition_costs = purchase_shipping_cost + repair_cost
    roi_limit = (available - roi_ratio * acquisition_costs) / (1 + roi_ratio)

    maximum = max(0.0, min(profit_limit, roi_limit))
    return math.floor(maximum * 100 + 1e-9) / 100
