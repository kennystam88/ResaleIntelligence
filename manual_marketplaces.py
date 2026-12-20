"""User-entered marketplace listings for the shared opportunity workspace."""
from contextlib import closing
from datetime import datetime, timezone
from urllib.parse import urlparse
import json
import re
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from database import get_connection
from sales_data import _authorise
from workspace_data import CATEGORIES

router = APIRouter(prefix="/api/workspace/manual-listings")


class ManualListing(BaseModel):
    listing_id: int | None = Field(default=None, gt=0)
    marketplace: Literal["Gumtree", "Vinted"]
    title: str = Field(min_length=1, max_length=250)
    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120)
    category: str
    condition: str = Field(default="Used", max_length=80)
    url: str = Field(min_length=12, max_length=1000)
    asking_price: float = Field(ge=0, le=1000000, allow_inf_nan=False)
    delivery: float = Field(default=0, ge=0, le=100000, allow_inf_nan=False)
    buyer_fee: float = Field(default=0, ge=0, le=100000, allow_inf_nan=False)


def manual_listings():
    with closing(get_connection()) as db:
        rows = db.execute("""SELECT l.id, l.title, l.marketplace, l.listing_url, l.condition,
            l.purchase_price, l.last_seen_at, l.listing_status, l.manual_details,
            p.brand, p.model, p.category FROM listings l LEFT JOIN products p ON p.id=l.product_id
            WHERE l.marketplace IN ('Gumtree','Vinted') AND l.manual_details IS NOT NULL
            ORDER BY l.id DESC""").fetchall()
    return [{**dict(r), "details": json.loads(r["manual_details"])} for r in rows]


@router.post("")
def save_manual_listing(data: ManualListing, x_admin_token: str | None = Header(default=None)):
    _authorise(x_admin_token)
    domain = {"Gumtree": "gumtree.com", "Vinted": "vinted.co.uk"}[data.marketplace]
    parsed = urlparse(data.url)
    if parsed.scheme not in ("http", "https") or not (parsed.hostname == domain or
            (parsed.hostname or "").endswith("." + domain)):
        raise HTTPException(422, detail="Enter a listing link from the selected marketplace.")
    if data.category not in CATEGORIES:
        raise HTTPException(422, detail="Choose an available category.")
    from product_matching import title_matches_product
    if not title_matches_product(data.title, data.brand, data.model):
        raise HTTPException(422, detail="Include the exact brand and model or style in the listing title.")
    now = datetime.now(timezone.utc).isoformat()
    total = round(data.asking_price + data.delivery + data.buyer_fee, 2)
    details = json.dumps({"asking_price": data.asking_price, "delivery": data.delivery, "buyer_fee": data.buyer_fee})
    normal = lambda v: re.sub(r"[^a-z0-9]", "", v.casefold())
    with closing(get_connection()) as db:
        products = db.execute("SELECT id, model FROM products WHERE lower(brand)=lower(?)", (data.brand,)).fetchall()
        product = next((p["id"] for p in products if normal(p["model"]) == normal(data.model)), None)
        if product is None:
            product = db.execute("INSERT INTO products (brand, model, category, description) VALUES (?,?,?,?)",
                                 (data.brand, data.model, data.category, "Manually recorded marketplace listing")).lastrowid
        if data.listing_id:
            existing = db.execute("""SELECT id FROM listings WHERE id=? AND manual_details IS NOT NULL
                AND marketplace IN ('Gumtree','Vinted')""", (data.listing_id,)).fetchone()
            if not existing:
                raise HTTPException(404, detail="Recorded listing not found.")
        else:
            existing = db.execute("""SELECT id FROM listings WHERE marketplace=? AND listing_url=?
                AND manual_details IS NOT NULL ORDER BY id DESC LIMIT 1""", (data.marketplace, data.url)).fetchone()
        if existing:
            listing_id = existing["id"]
            db.execute("""UPDATE listings SET product_id=?, marketplace=?, listing_url=?, title=?, condition=?, purchase_price=?,
                last_seen_at=?, listing_status='active', manual_details=? WHERE id=?""",
                (product, data.marketplace, data.url, data.title, data.condition, total, now, details, listing_id))
        else:
            listing_id = db.execute("""INSERT INTO listings
                (product_id, marketplace, title, listing_url, purchase_price, condition, is_demo, last_seen_at, manual_details)
                VALUES (?,?,?,?,?,?,0,?,?)""",
                (product, data.marketplace, data.title, data.url, total, data.condition, now, details)).lastrowid
        from ebay_scanner import record_listing_price
        record_listing_price(db, listing_id, total, now)
        db.commit()
    return {"listing_id": listing_id, "purchase_price": total}


@router.post("/{listing_id}/archive")
def archive_manual_listing(listing_id: int, x_admin_token: str | None = Header(default=None)):
    _authorise(x_admin_token)
    with closing(get_connection()) as db:
        result = db.execute("""UPDATE listings SET listing_status='archived'
            WHERE id=? AND manual_details IS NOT NULL AND marketplace IN ('Gumtree','Vinted')""", (listing_id,))
        db.commit()
    return {"archived": bool(result.rowcount)}
