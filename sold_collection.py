"""Opt-in, restart-safe daily sold-comparable collection."""
import asyncio
import os
from contextlib import closing
from datetime import datetime, timedelta, timezone

from database import get_connection
from sold_comps import _sync_product_sales


def collection_enabled():
    return os.getenv("SOLD_COLLECTION_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def collect_once(queue_factory, now=None):
    """Attempt at most one provider search per UTC day, across all instances."""
    if not collection_enabled():
        return {"status": "disabled"}
    api_key = os.getenv("SOLDCOMPS_API_KEY", "").strip()
    if not api_key:
        return {"status": "provider_not_configured"}
    now = now or datetime.now(timezone.utc)
    day = now.astimezone(timezone.utc).date().isoformat()
    cutoff = (now - timedelta(days=7)).isoformat()
    with closing(get_connection()) as connection:
        if connection.execute("SELECT id FROM sold_collection_runs WHERE id=?", (day,)).fetchone():
            return {"status": "daily_limit_reached"}
        recent = {row["product_id"] for row in connection.execute(
            "SELECT product_id FROM sold_collection_runs WHERE started_at > ?", (cutoff,)).fetchall()}
    candidate = next((entry for entry in queue_factory() if entry["product_id"] not in recent), None)
    if candidate is None:
        return {"status": "no_candidates"}
    with closing(get_connection()) as connection:
        claim = connection.execute("""INSERT INTO sold_collection_runs
            (id, product_id, status, imported, started_at) VALUES (?, ?, 'running', 0, ?)
            ON CONFLICT (id) DO NOTHING""", (day, candidate["product_id"], now.isoformat()))
        connection.commit()
        if claim.rowcount != 1:
            return {"status": "daily_limit_reached"}
    try:
        result = _sync_product_sales(candidate["product_id"], 25, api_key, candidate["query"],
                                     target_capacity=candidate.get("storage_capacity_gb"))
        status, imported = "completed", result["sales_imported"]
    except Exception:
        status, imported = "failed", 0
    with closing(get_connection()) as connection:
        connection.execute("UPDATE sold_collection_runs SET status=?, imported=? WHERE id=?",
                           (status, imported, day))
        connection.commit()
    return {"status": status, "imported": imported}


def collection_status():
    with closing(get_connection()) as connection:
        last = connection.execute("SELECT id, status, imported, started_at FROM sold_collection_runs "
                                  "ORDER BY started_at DESC LIMIT 1").fetchone()
    return {"enabled": collection_enabled(), "provider_configured": bool(os.getenv("SOLDCOMPS_API_KEY", "").strip()),
            "daily_search_limit": 1, "maximum_credits_per_search": 45,
            "last_run": dict(last) if last else None}


async def run_collection_forever(queue_factory):
    while True:
        try:
            await asyncio.to_thread(collect_once, queue_factory)
        except Exception:
            # A transient database failure can be retried on the next check.
            pass
        await asyncio.sleep(3600)
