"""Optional daily email digest of newly qualifying strong opportunities."""
import asyncio
import os
import smtplib
from contextlib import closing
from datetime import datetime, timezone
from email.message import EmailMessage

from database import get_connection


def email_settings():
    try:
        port = int(os.getenv("SMTP_PORT", "465"))
    except ValueError:
        port = 0
    return {"enabled": os.getenv("EMAIL_ALERTS_ENABLED", "").lower() in {"1", "true", "yes", "on"},
            "daily_summary": os.getenv("EMAIL_DAILY_SUMMARY_ENABLED", "").lower() in {"1", "true", "yes", "on"},
            "recipient": os.getenv("ALERT_EMAIL_TO", "").strip(),
            "sender": os.getenv("ALERT_EMAIL_FROM", "").strip(),
            "host": os.getenv("SMTP_HOST", "").strip(),
            "port": port,
            "username": os.getenv("SMTP_USERNAME", "").strip(),
            "password": os.getenv("SMTP_PASSWORD", "")}


def _send_digest(settings, rows):
    message = EmailMessage()
    message["From"] = settings["sender"]
    message["To"] = settings["recipient"]
    message["Subject"] = f"Resale Intelligence — {len(rows)} bargain(s)"
    lines = ["Evidence-backed opportunities. Estimates require your review.", ""]
    for row in rows:
        item, profit = row["item"], row["profit"]
        lines.extend([item["title"], f"Buy £{item['purchase_price']:.2f} · "
                      f"Estimated profit £{profit['net_profit']:.2f} · ROI {profit['roi']:.1f}%",
                      item["listing_url"] or "", ""])
    message.set_content("\n".join(lines))
    with smtplib.SMTP_SSL(settings["host"], settings["port"], timeout=30) as smtp:
        if settings["username"]:
            smtp.login(settings["username"], settings["password"])
        smtp.send_message(message)


def email_alert_status():
    settings = email_settings()
    with closing(get_connection()) as connection:
        last = connection.execute("SELECT id, status, started_at FROM email_alert_runs "
                                  "ORDER BY started_at DESC LIMIT 1").fetchone()
    return {"enabled": settings["enabled"],
            "configured": bool(settings["recipient"] and settings["sender"] and settings["host"]
                               and 0 < settings["port"] < 65536),
            "daily_summary": settings["daily_summary"], "last_run": dict(last) if last else None}


def deliver_alerts(rows_factory, now=None, sender=_send_digest):
    settings = email_settings()
    if not settings["enabled"]:
        return "disabled"
    if not all(settings[key] for key in ("recipient", "sender", "host")) or not 0 < settings["port"] < 65536:
        return "not_configured"
    now = now or datetime.now(timezone.utc)
    day = now.astimezone(timezone.utc).date().isoformat()
    with closing(get_connection()) as connection:
        if connection.execute("SELECT id FROM email_alert_runs WHERE id=?", (day,)).fetchone():
            return "daily_limit_reached"
        reserved = {row["id"] for row in connection.execute("SELECT id FROM email_alert_items").fetchall()}
    rows = [row for row in rows_factory() if not row["item"]["is_demo"]
            and row["score"]["eligible"] and (settings["daily_summary"] or row["score"]["rating"] == "STRONG")
            and row["profit"] and (settings["daily_summary"] or str(row["item"]["id"]) not in reserved)][:10]
    if not rows:
        return "no_new_alerts"
    with closing(get_connection()) as connection:
        claim = connection.execute("INSERT INTO email_alert_runs (id, status, started_at) "
                                   "VALUES (?, 'sending', ?) ON CONFLICT (id) DO NOTHING", (day, now.isoformat()))
        if claim.rowcount != 1:
            connection.rollback()
            return "daily_limit_reached"
        for row in rows:
            connection.execute("INSERT INTO email_alert_items (id, run_id) VALUES (?, ?) ON CONFLICT (id) DO NOTHING",
                               (str(row["item"]["id"]), day))
        connection.commit()
    try:
        sender(settings, rows)
        status = "sent"
    except Exception:
        # Delivery may have succeeded before a connection error. Keep the
        # reservation so an uncertain delivery is not repeated automatically.
        status = "delivery_uncertain"
    with closing(get_connection()) as connection:
        connection.execute("UPDATE email_alert_runs SET status=? WHERE id=?", (status, day))
        connection.commit()
    return status


async def run_email_alerts_forever(rows_factory):
    while True:
        try:
            await asyncio.to_thread(deliver_alerts, rows_factory)
        except Exception:
            pass
        await asyncio.sleep(3600)
