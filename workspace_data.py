"""Personal buying workspace and persisted preferences."""
import json
from contextlib import closing
from datetime import date
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from database import get_connection
from sales_data import _authorise

router = APIRouter(prefix="/api/workspace", tags=["Buying workspace"])
CATEGORIES = ["Power Tools", "Collectibles", "Games Consoles", "Cameras", "Home Appliances",
              "Garden Equipment", "Bicycles and Fitness", "Musical Instruments", "Computer Components",
              "Computers", "Phones and Tablets", "Audio", "Hand Tools", "Networking",
              "Baby and Kids", "Clothing and Footwear", "Accessories", "Other / Unclassified"]


class WorkspaceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class BuyingRules(WorkspaceModel):
    min_buy: float = Field(default=15, ge=0, le=100000)
    max_buy: float = Field(default=80, ge=0, le=100000)
    min_profit: float = Field(default=10, ge=0, le=100000)
    min_roi: float = Field(default=20, ge=0, le=10000)
    fee_rate: float = Field(default=.135, ge=0, le=1)
    postage: float = Field(default=4.5, ge=0, le=10000)
    packaging: float = Field(default=.5, ge=0, le=10000)
    repairs: float = Field(default=0, ge=0, le=10000)
    returns: float = Field(default=0, ge=0, le=10000)
    categories: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_rules(self):
        if self.max_buy <= self.min_buy or any(c not in CATEGORIES for c in self.categories):
            raise ValueError("Check the budget range and selected categories.")
        return self


class Purchase(WorkspaceModel):
    title: str = Field(min_length=1, max_length=250)
    category: str = "Other / Unclassified"
    bought_at: date
    purchase_price: float = Field(ge=0, le=1000000)
    sale_price: float | None = Field(default=None, ge=0, le=1000000)
    estimated_profit: float | None = Field(default=None, ge=-1000000, le=1000000)
    fees: float = Field(default=0, ge=0, le=100000)
    postage: float = Field(default=0, ge=0, le=100000)
    other_costs: float = Field(default=0, ge=0, le=100000)
    sold_at: date | None = None
    returned: bool = False
    return_cost: float = Field(default=0, ge=0, le=100000)
    listing_title: str = Field(default="", max_length=250)
    source_listing_id: int | None = Field(default=None, gt=0)
    asking_price: float | None = Field(default=None, ge=0, le=1000000)
    original_asking_price: float | None = Field(default=None, ge=0, le=1000000)
    stock_ref: str = Field(default="", max_length=40)
    storage_location: str = Field(default="", max_length=100)
    listed_channel: str = Field(default="", max_length=80)
    sold_channel: str = Field(default="", max_length=80)
    preparation: list[str] = Field(default_factory=list, max_length=10)
    photos: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def photo_size(self):
        if any(len(photo) > 400000 or not photo.startswith("data:image/jpeg;base64,") for photo in self.photos):
            raise ValueError("Use the workspace photo uploader for photos up to 300 KB.")
        return self


class SavedSearch(WorkspaceModel):
    term: str = Field(min_length=1, max_length=100)
    enabled: bool = True
    target_price: float | None = Field(default=None, ge=0, le=100000)


class StudioSettings(WorkspaceModel):
    budget: float = Field(default=250, ge=0, le=1000000)
    travel: float = Field(default=0, ge=0, le=10000)
    scan_minutes: int | None = Field(default=None, ge=5, le=1440)
    minimum_alert_profit: float = Field(default=20, ge=0, le=100000)
    alert_enabled: bool = False
    stock_review_days: int = Field(default=30, ge=1, le=365)
    local_area: str = Field(default="", max_length=80)
    alert_categories: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_categories(self):
        if any(c not in CATEGORIES for c in self.alert_categories):
            raise ValueError("Choose an available alert category.")
        return self


class Decision(WorkspaceModel):
    listing_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=250)
    outcome: Literal["buy", "consider", "skip"]
    decided_at: date
    predicted_profit: float | None = Field(default=None, ge=-1000000, le=1000000)
    checks: list[str] = Field(default_factory=list, max_length=10)
    category: str = Field(default="Other / Unclassified", max_length=100)


class Comparison(WorkspaceModel):
    title: str = Field(min_length=1, max_length=250)
    marketplace: Literal["Gumtree", "Facebook Marketplace", "Vinted", "eBay UK", "Other"]
    price: float = Field(gt=0, le=1000000)
    kind: Literal["asking", "sold"] = "asking"
    observed_at: date
    url: str = Field(default="", max_length=1000)


class InboxItem(WorkspaceModel):
    listing_id: int = Field(gt=0)
    status: Literal["new", "reviewed", "dismissed"] = "new"
    note: str = Field(default="", max_length=500)
    specification_checks: list[str] = Field(default_factory=list, max_length=12)
    last_profit: float | None = None
    last_rank: int | None = Field(default=None, ge=1)


class LabSettings(WorkspaceModel):
    misspelling_searches: bool = False
    clearance_searches: bool = False
    dashboard_sections: list[str] = Field(default_factory=lambda: ["inbox", "analysis", "evidence", "money", "stock", "review"], max_length=6)
    weekly_reinvestment: float = Field(default=50, ge=0, le=100)
    weekly_notes: str = Field(default="", max_length=4000)
    marketplace_fee_rates: dict[str, float] = Field(default_factory=dict)
    selling_channel: str = "eBay UK"
    review_checks: dict[str, list[str]] = Field(default_factory=dict)


class Workspace(WorkspaceModel):
    rules: BuyingRules = Field(default_factory=BuyingRules)
    watchlist: list[int] = Field(default_factory=list, max_length=500)
    purchases: list[Purchase] = Field(default_factory=list, max_length=500)
    comparisons: list[Comparison] = Field(default_factory=list, max_length=500)
    searches: list[SavedSearch] = Field(default_factory=list, max_length=30)
    studio_settings: StudioSettings = Field(default_factory=StudioSettings)
    decisions: list[Decision] = Field(default_factory=list, max_length=1000)
    inbox: list[InboxItem] = Field(default_factory=list, max_length=2000)
    excluded_evidence: list[int] = Field(default_factory=list, max_length=5000)
    reviewed_evidence: list[int] = Field(default_factory=list, max_length=5000)
    approved_evidence: list[int] = Field(default_factory=list, max_length=5000)
    lab_settings: LabSettings = Field(default_factory=LabSettings)

    @model_validator(mode="after")
    def assign_stock_references(self):
        used = {p.stock_ref for p in self.purchases if p.stock_ref}
        for p in self.purchases:
            if not p.stock_ref:
                ref = "ST-" + uuid4().hex[:10].upper()
                while ref in used:
                    ref = "ST-" + uuid4().hex[:10].upper()
                p.stock_ref = ref
                used.add(ref)
        if sum(len(photo) for p in self.purchases for photo in p.photos) > 6_000_000:
            raise ValueError("Workspace photos exceed the 6 MB total limit.")
        return self


class WorkspaceUpdate(WorkspaceModel):
    version: int = Field(ge=0)
    workspace: Workspace


def load_workspace():
    with closing(get_connection()) as connection:
        row = connection.execute("SELECT version, payload FROM workspace_state WHERE id='default'").fetchone()
    return {"version": row["version"], "workspace": json.loads(row["payload"])} if row else {
        "version": 0, "workspace": Workspace().model_dump(mode="json")}


def saved_rules():
    state = load_workspace()
    return BuyingRules.model_validate(state["workspace"]["rules"]) if state["version"] else None


@router.get("")
def get_workspace(x_admin_token: str | None = Header(default=None)):
    _authorise(x_admin_token)
    return {**load_workspace(), "categories": CATEGORIES}


@router.put("")
def update_workspace(data: WorkspaceUpdate, x_admin_token: str | None = Header(default=None)):
    _authorise(x_admin_token)
    payload = data.workspace.model_dump_json()
    with closing(get_connection()) as connection:
        if data.version == 0:
            result = connection.execute("INSERT INTO workspace_state (id, version, payload) VALUES ('default', 1, ?) "
                                        "ON CONFLICT (id) DO NOTHING", (payload,))
        else:
            result = connection.execute("UPDATE workspace_state SET version=version+1, payload=? "
                                        "WHERE id='default' AND version=?", (payload, data.version))
        if result.rowcount != 1:
            connection.rollback()
            raise HTTPException(status_code=409, detail="Workspace changed. Reload before saving.")
        connection.commit()
    return {"version": data.version + 1, "workspace": data.workspace.model_dump(mode="json"), "categories": CATEGORIES}


@router.get("/watchlist")
def get_watchlist(x_admin_token: str | None = Header(default=None)):
    _authorise(x_admin_token)
    ids = load_workspace()["workspace"]["watchlist"]
    if not ids:
        return {"listings": []}
    with closing(get_connection()) as connection:
        rows = connection.execute("SELECT id, title, listing_url, purchase_price, listing_status, last_seen_at "
                                  "FROM listings WHERE id IN (" + ",".join("?" for _ in ids) + ")", ids).fetchall()
        result = []
        for row in rows:
            history = connection.execute("SELECT price, observed_at FROM listing_price_history WHERE listing_id=? "
                                         "ORDER BY id DESC LIMIT 20", (row["id"],)).fetchall()
            result.append({**dict(row), "history": [dict(point) for point in history]})
    return {"listings": result}
