"""Freshness describes recent observation, not confirmed availability."""
from datetime import datetime, timedelta, timezone
from contextlib import closing

FRESHNESS_HOURS = 48


def is_recently_seen(value, now=None):
    if not value:
        return False
    try:
        seen = datetime.fromisoformat(str(value))
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=timezone.utc)
        now = now or datetime.now(timezone.utc)
        return now - timedelta(hours=FRESHNESS_HOURS) <= seen <= now + timedelta(minutes=5)
    except (ValueError, TypeError):
        return False


def freshness_summary():
    from database import get_connection
    with closing(get_connection()) as connection:
        rows = connection.execute("""SELECT last_seen_at, listing_status FROM listings
            WHERE marketplace='eBay UK' AND COALESCE(is_demo, 0)=0
            AND listing_status IN ('active', 'stale')""").fetchall()
    recent = sum(row["listing_status"] == "active" and is_recently_seen(row["last_seen_at"]) for row in rows)
    return {"window_hours": FRESHNESS_HOURS, "recent": recent, "unconfirmed_or_stale": len(rows) - recent,
            "note": "Not recently seen in search results; availability is unconfirmed."}
