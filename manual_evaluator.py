"""Manual, admin-authenticated bargain evaluation using verified sales first."""
from contextlib import closing

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field

from database import get_connection
from sales_data import _authorise
from market_valuation import get_market_valuations
from product_matching import extract_storage_capacity
from claude_research import research_listing, _enough_verified_evidence
from profit_calculator import calculate_profit, calculate_max_purchase_price
from workspace_data import saved_rules, BuyingRules, load_workspace

router = APIRouter(tags=["Manual bargain evaluator"])


class ManualEvaluationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120)
    category: str = Field(default="Other / Unclassified", max_length=80)
    asking_price: float = Field(gt=0, le=1000000)
    condition: str = Field(default="Used", min_length=1, max_length=80)
    accessories: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=1000)
    selling_channel: str = Field(default="eBay UK", max_length=80)
    repair_cost: float = Field(default=0, ge=0, le=100000)
    purchase_shipping_cost: float = Field(default=0, ge=0, le=100000)
    resale_override: float | None = Field(default=None, gt=0, le=1000000)


@router.get("/manual-evaluator")
def manual_evaluator_page():
    return FileResponse(Path(__file__).with_name("manual-evaluator.html"), media_type="text/html")


@router.get("/manual-evaluator.js")
def manual_evaluator_script():
    return FileResponse(Path(__file__).with_name("manual-evaluator.js"), media_type="text/javascript")


@router.post("/api/manual-evaluator/assess")
def assess_manual_bargain(data: ManualEvaluationInput, x_admin_token: str | None = Header(default=None)):
    _authorise(x_admin_token)
    brand, model = data.brand.strip(), data.model.strip()
    title = " ".join(part for part in (brand, model, data.accessories.strip()) if part)
    with closing(get_connection()) as connection:
        product = connection.execute(
            "SELECT id FROM products WHERE lower(brand)=lower(?) AND lower(model)=lower(?) ORDER BY id LIMIT 1",
            (brand, model),
        ).fetchone()
        if product:
            product_id = product["id"]
        else:
            created = connection.execute(
                "INSERT INTO products (brand, model, category, description) VALUES (?, ?, ?, ?)",
                (brand, model, data.category, "Created by manual bargain evaluator"),
            )
            product_id = created.lastrowid
            connection.commit()

    listing = {
        "product_id": product_id, "brand": brand, "model": model, "category": data.category,
        "title": title, "purchase_price": data.asking_price, "condition": data.condition,
        "research_notes": data.notes, "verified_sales": [],
    }
    capacity = extract_storage_capacity(title)
    workspace = load_workspace()["workspace"]
    key = (product_id, data.condition, capacity)
    valuation = get_market_valuations(
        [key],
        excluded_sale_ids=set(workspace.get("excluded_evidence", [])),
        approved_sale_ids=set(workspace.get("approved_evidence", [])),
    ).get(key, {"valuation_available": False, "sales_count": 0,
                "recent_sales_count": 0, "confidence_score": 0, "reason": "No verified comparable sales found."})

    research = research_listing(listing, valuation)
    # research_listing refreshes valuation after the SoldComps attempt.
    valuation = research.get("valuation", valuation)
    rules = saved_rules() or BuyingRules()
    fee_rate = rules.fee_rate
    configured_fee = workspace.get("lab_settings", {}).get("marketplace_fee_rates", {}).get(data.selling_channel)
    if configured_fee is not None and 0 <= configured_fee <= 100:
        fee_rate = configured_fee / 100
    costs = {
        "selling_fee_rate": fee_rate, "postage_cost": rules.postage,
        "packaging_cost": rules.packaging, "repair_cost": data.repair_cost,
        "return_allowance": rules.returns, "purchase_shipping_cost": data.purchase_shipping_cost,
    }

    resale = data.resale_override
    valuation_source = "user_override" if resale is not None else "verified_completed_sales"
    if resale is None and valuation.get("valuation_available"):
        resale = valuation.get("median_price")
    if resale is None:
        return {
            "decision": "INSUFFICIENT EVIDENCE", "asking_price": data.asking_price,
            "valuation": valuation, "research": research, "resale_estimate": None,
            "profit": None, "maximum_purchase_price": None,
            "message": "No reliable numeric resale estimate is available. Claude research is advisory only; enter a conservative resale estimate if you want a what-if calculation.",
        }

    profit = calculate_profit(
        data.asking_price, resale, minimum_profit=rules.min_profit,
        minimum_roi=rules.min_roi, **costs,
    )
    maximum = calculate_max_purchase_price(
        resale, target_profit=rules.min_profit, minimum_roi=rules.min_roi, **costs,
    )
    # An AI estimate or user override must never create a verified BUY signal.
    verified = _enough_verified_evidence(valuation) and valuation_source == "verified_completed_sales"
    decision = "INSUFFICIENT EVIDENCE"
    if verified:
        decision = "BUY" if profit["recommended"] else ("NEGOTIATE" if maximum > 0 and data.asking_price > maximum else "PASS")
    return {
        "decision": decision, "asking_price": data.asking_price,
        "resale_estimate": resale,
        "resale_estimate_range": ({"low": valuation.get("minimum_price"), "high": valuation.get("maximum_price")}
                                  if valuation.get("valuation_available") else None),
        "confidence_level": ("High" if valuation.get("confidence_score", 0) >= 80 else
                             "Moderate" if valuation.get("confidence_score", 0) >= 60 else "Low"),
        "valuation_source": valuation_source,
        "valuation": valuation, "research": research, "profit": profit,
        "maximum_purchase_price": maximum, "costs": costs,
        "message": ("Based on sufficient verified completed-sale evidence." if verified else
                    "This is a scenario only. The evidence does not meet the minimum threshold of 4 verified sales, including 3 within 90 days, and 70/100 confidence; it cannot produce a BUY recommendation."),
    }
