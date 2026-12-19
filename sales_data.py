"""Authenticated manual import of evidenced completed-sale records.

Only records submitted through this endpoint are marked verified. The operator
must check that the evidence URL is an actual completed sale for the exact
product and condition; asking prices are not valid evidence.
"""
import csv
import hmac
import io
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Body, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from database import get_connection

router = APIRouter(prefix="/api/admin", tags=["Completed-sale data"])
TOKEN_ENV = "RESALE_ADMIN_TOKEN"


class CompletedSaleInput(BaseModel):
    model_config = {"str_strip_whitespace": True, "allow_inf_nan": False}

    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120)
    category: str = Field(default="Other / Unclassified", max_length=80)
    marketplace: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=250)
    sale_price: float = Field(gt=0, le=1000000)
    postage_price: float = Field(default=0, ge=0, le=100000)
    condition: str = Field(min_length=1, max_length=80)
    sold_at: str = Field(min_length=10, max_length=40)
    evidence_url: str = Field(min_length=12, max_length=1000)
    external_sale_id: str | None = Field(default=None, max_length=150)


def _authorise(token: str | None):
    expected = os.getenv(TOKEN_ENV, "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail=f"Admin import is disabled. Configure {TOKEN_ENV} in the hosting environment."
        )
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Invalid admin token")


def _parse_sold_at(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="sold_at must be an ISO-8601 date/time.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    parsed = parsed.astimezone(timezone.utc)
    if parsed > datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="sold_at cannot be in the future.")
    return parsed.isoformat()


@router.get("/products")
def list_products(x_admin_token: str | None = Header(default=None)):
    """List product IDs so imported sales can be matched to the correct model."""
    _authorise(x_admin_token)
    from contextlib import closing
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """SELECT id, brand, model, category FROM products
               WHERE COALESCE(description, '') NOT LIKE 'Fictional demonstration%'
               ORDER BY brand, model LIMIT 1000"""
        ).fetchall()
    return {"count": len(rows), "products": [dict(row) for row in rows]}


@router.get("/completed-sales.csv")
def export_completed_sales(x_admin_token: str | None = Header(default=None)):
    """Download the completed-sale evidence table as a CSV backup."""
    _authorise(x_admin_token)
    from contextlib import closing
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """SELECT cs.id, p.brand, p.model, p.category, cs.marketplace,
                      cs.external_sale_id, cs.title, cs.sale_price,
                      cs.postage_price, cs.condition, cs.sold_at,
                      cs.listing_url AS evidence_url, cs.data_source, cs.verified
               FROM completed_sales cs
               JOIN products p ON p.id=cs.product_id
               ORDER BY cs.sold_at DESC, cs.id DESC"""
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "sale_id", "brand", "model", "category", "marketplace",
        "external_sale_id", "title", "sale_price", "postage_price",
        "condition", "sold_at", "evidence_url", "data_source", "verified"
    ])
    writer.writerows([
        [row[column] for column in (
            "id", "brand", "model", "category", "marketplace",
            "external_sale_id", "title", "sale_price", "postage_price",
            "condition", "sold_at", "evidence_url", "data_source", "verified"
        )]
        for row in rows
    ])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="resale_completed_sales.csv"'}
    )


@router.post("/completed-sales/import-csv")
def import_completed_sales_csv(
    csv_text: str = Body(..., media_type="text/csv"),
    x_admin_token: str | None = Header(default=None)
):
    """Bulk-import evidenced sales from CSV; invalid rows are reported, not guessed."""
    _authorise(x_admin_token)
    if len(csv_text.encode("utf-8")) > 1_000_000:
        raise HTTPException(status_code=413, detail="CSV import is limited to 1 MB.")
    reader = csv.DictReader(io.StringIO(csv_text))
    required = {
        "brand", "model", "marketplace", "title", "sale_price",
        "condition", "sold_at", "evidence_url"
    }
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise HTTPException(
            status_code=422,
            detail={"required_columns": sorted(required),
                    "optional_columns": ["category", "postage_price", "external_sale_id"]}
        )

    imported = 0
    rejected = []
    for row_number, row in enumerate(reader, start=2):
        if row_number > 1001:
            rejected.append({"row": row_number, "error": "Maximum 1000 data rows per import."})
            break
        try:
            sale = CompletedSaleInput(
                brand=row.get("brand", ""),
                model=row.get("model", ""),
                category=row.get("category") or "Other / Unclassified",
                marketplace=row.get("marketplace", ""),
                title=row.get("title", ""),
                sale_price=row.get("sale_price", ""),
                postage_price=row.get("postage_price") or 0,
                condition=row.get("condition", ""),
                sold_at=row.get("sold_at", ""),
                evidence_url=row.get("evidence_url", ""),
                external_sale_id=row.get("external_sale_id") or None
            )
            add_completed_sale(sale, x_admin_token)
            imported += 1
        except (HTTPException, ValueError, TypeError) as error:
            detail = error.detail if isinstance(error, HTTPException) else str(error)
            rejected.append({"row": row_number, "error": str(detail)})

    return {
        "imported": imported,
        "rejected": len(rejected),
        "row_errors": rejected[:50],
        "message": "Review every rejected row. Imported records are marked verified based on your evidence check."
    }


@router.post("/completed-sales", status_code=201)
def add_completed_sale(
    sale: CompletedSaleInput,
    x_admin_token: str | None = Header(default=None)
):
    """Import one evidenced completed sale; never use an active asking price."""
    _authorise(x_admin_token)

    parsed_url = urlparse(sale.evidence_url)
    if parsed_url.scheme != "https" or not parsed_url.netloc:
        raise HTTPException(status_code=422, detail="evidence_url must be a valid HTTPS URL.")

    sold_at = _parse_sold_at(sale.sold_at)
    brand = sale.brand.strip()
    model = re.sub(r"\s+", " ", sale.model).strip()
    marketplace = sale.marketplace.strip()
    title = sale.title.strip()
    condition = sale.condition.strip()
    external_sale_id = (sale.external_sale_id or "").strip() or None

    from contextlib import closing
    with closing(get_connection()) as connection:
        product = connection.execute(
            """SELECT id FROM products
               WHERE lower(trim(brand))=lower(?) AND lower(trim(model))=lower(?)
               ORDER BY id LIMIT 1""",
            (brand, model)
        ).fetchone()

        if product:
            product_id = product["id"]
        else:
            cursor = connection.execute(
                "INSERT INTO products (brand, model, category) VALUES (?, ?, ?)",
                (brand, model, sale.category.strip() or "Other / Unclassified")
            )
            product_id = cursor.lastrowid

        duplicate = connection.execute(
            """SELECT id FROM completed_sales
               WHERE listing_url=? OR
                     (CAST(? AS TEXT) IS NOT NULL AND marketplace=? AND external_sale_id=?)
               LIMIT 1""",
            (sale.evidence_url, external_sale_id, marketplace, external_sale_id)
        ).fetchone()
        if duplicate:
            raise HTTPException(
                status_code=409,
                detail=f"This evidence URL or external sale ID is already recorded (sale ID {duplicate['id']})."
            )

        cursor = connection.execute(
            """INSERT INTO completed_sales
               (product_id, marketplace, external_sale_id, title, sale_price,
                postage_price, condition, sold_at, listing_url, data_source, verified)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual_verified', 1)""",
            (product_id, marketplace, external_sale_id, title,
             sale.sale_price, sale.postage_price, condition, sold_at, sale.evidence_url)
        )
        connection.commit()

    return {
        "status": "recorded",
        "sale_id": cursor.lastrowid,
        "product_id": product_id,
        "verified": True,
        "message": "Recorded as verified. This relies on the operator having checked the linked completed-sale evidence."
    }
