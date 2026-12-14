"""eBay Marketplace Account Deletion notification endpoint.

Required environment variables:
    EBAY_NOTIFICATION_ENDPOINT
    EBAY_NOTIFICATION_VERIFICATION_TOKEN
    EBAY_CLIENT_ID
    EBAY_CLIENT_SECRET

The endpoint must be deployed at the exact public HTTPS URL configured in eBay.
Do not use localhost for eBay's endpoint challenge.
"""
from dotenv import load_dotenv
load_dotenv()
import base64
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from database import get_connection

router = APIRouter(tags=["eBay notifications"])

EBAY_API_BASE = "https://api.ebay.com"
TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
PUBLIC_KEY_URL = f"{EBAY_API_BASE}/commerce/notification/v1/public_key/"
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,80}$")


def _required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _get_notification_endpoint() -> str:
    endpoint = _required_setting("EBAY_NOTIFICATION_ENDPOINT")
    if not endpoint.startswith("https://"):
        raise RuntimeError("EBAY_NOTIFICATION_ENDPOINT must start with https://")
    return endpoint.rstrip("/")


def _get_verification_token() -> str:
    token = _required_setting("EBAY_NOTIFICATION_VERIFICATION_TOKEN")
    if not TOKEN_PATTERN.fullmatch(token):
        raise RuntimeError(
            "EBAY_NOTIFICATION_VERIFICATION_TOKEN must be 32–80 characters "
            "using only letters, numbers, underscores or hyphens."
        )
    return token


def _challenge_response(challenge_code: str) -> str:
    endpoint = _get_notification_endpoint()
    verification_token = _get_verification_token()
    message = (challenge_code + verification_token + endpoint).encode("utf-8")
    return hashlib.sha256(message).hexdigest()


@router.get("/ebay/notifications")
async def ebay_notification_challenge(challenge_code: str | None = None):
    """Respond to eBay's endpoint-ownership challenge."""
    if not challenge_code:
        raise HTTPException(status_code=400, detail="Missing challenge_code")

    try:
        response_hash = _challenge_response(challenge_code)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return JSONResponse(
        status_code=200,
        content={"challengeResponse": response_hash},
    )


def _oauth_access_token() -> str:
    client_id = _required_setting("EBAY_CLIENT_ID")
    client_secret = _required_setting("EBAY_CLIENT_SECRET")
    credentials = base64.b64encode(
        f"{client_id}:{client_secret}".encode("utf-8")
    ).decode("ascii")

    request = urllib.request.Request(
        TOKEN_URL,
        data=urllib.parse.urlencode(
            {
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope",
            }
        ).encode("ascii"),
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            token_data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("Could not obtain an eBay OAuth token.") from exc

    access_token = token_data.get("access_token")
    if not access_token:
        raise RuntimeError("eBay OAuth response did not contain an access token.")
    return access_token


@lru_cache(maxsize=16)
def _fetch_public_key(public_key_id: str) -> str:
    """Fetch and cache an eBay notification public key for one hour."""
    access_token = _oauth_access_token()
    url = PUBLIC_KEY_URL + urllib.parse.quote(public_key_id, safe="")
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            key_data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("Could not retrieve the eBay notification public key.") from exc

    public_key = key_data.get("key") or key_data.get("publicKey")
    if not public_key or not isinstance(public_key, str):
        raise RuntimeError("eBay public-key response did not contain a usable key.")

    # The API's key response is cached in-process. Cache expiry is handled below
    # by clearing the cache periodically, rather than making a request per event.
    return public_key


_last_key_cache_clear = 0.0


def _load_public_key(public_key_text: str):
    try:
        from cryptography.hazmat.primitives import serialization
    except ImportError as exc:
        raise RuntimeError(
            "Missing cryptography package. Install it with: "
            ".\\.venv\\Scripts\\python.exe -m pip install cryptography"
        ) from exc

    key_bytes = public_key_text.encode("utf-8")
    if "BEGIN PUBLIC KEY" not in public_key_text:
        # Some API responses return a base64-encoded DER SubjectPublicKeyInfo.
        try:
            key_bytes = base64.b64decode(public_key_text, validate=True)
        except Exception as exc:
            raise RuntimeError("Unrecognised eBay public-key format.") from exc

    try:
        return serialization.load_pem_public_key(key_bytes)
    except ValueError:
        try:
            return serialization.load_der_public_key(key_bytes)
        except ValueError as exc:
            raise RuntimeError("Could not parse the eBay public key.") from exc


def _verify_ebay_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Validate eBay's ECC signature against the exact raw JSON request body."""
    if not signature_header:
        return False

    try:
        decoded = base64.b64decode(signature_header, validate=True)
        signature_info = json.loads(decoded.decode("utf-8"))
        key_id = signature_info.get("kid") or signature_info.get("keyId")
        signature_b64 = signature_info.get("signature")
        algorithm = str(signature_info.get("alg", "ecdsa")).lower()
        digest = str(signature_info.get("digest", "SHA256")).upper()

        if not key_id or not signature_b64:
            return False
        if algorithm not in {"ecdsa", "ec"} or digest != "SHA256":
            return False

        global _last_key_cache_clear
        now = time.monotonic()
        if now - _last_key_cache_clear > 3600:
            _fetch_public_key.cache_clear()
            _last_key_cache_clear = now

        public_key_text = _fetch_public_key(str(key_id))
        public_key = _load_public_key(public_key_text)

        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec

        signature = base64.b64decode(signature_b64, validate=True)
        public_key.verify(signature, raw_body, ec.ECDSA(hashes.SHA256()))
        return True
    except Exception:
        return False


def _record_notification(notification_id: str, topic: str, status: str) -> None:
    """Persist a minimal audit record; do not store eBay user identifiers/tokens."""
    connection = get_connection()
    try:
        connection.execute(
            """
            INSERT OR IGNORE INTO ebay_notifications
                (notification_id, topic, received_at, processing_status)
            VALUES (?, ?, ?, ?)
            """,
            (
                notification_id,
                topic,
                datetime.now(timezone.utc).isoformat(),
                status,
            ),
        )
        connection.commit()
    finally:
        connection.close()


@router.post("/ebay/notifications")
async def receive_ebay_notification(
    request: Request,
    x_ebay_signature: str | None = Header(default=None, alias="X-EBAY-SIGNATURE"),
):
    """Acknowledge only notifications whose eBay signature validates."""
    raw_body = await request.body()

    if not _verify_ebay_signature(raw_body, x_ebay_signature):
        raise HTTPException(status_code=412, detail="Invalid eBay notification signature")

    try:
        payload: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON notification") from exc

    metadata = payload.get("metadata") or {}
    notification = payload.get("notification") or {}
    topic = metadata.get("topic")
    notification_id = notification.get("notificationId")

    if not isinstance(topic, str) or not isinstance(notification_id, str):
        raise HTTPException(status_code=400, detail="Notification is missing required fields")

    if topic != "MARKETPLACE_ACCOUNT_DELETION":
        raise HTTPException(status_code=400, detail="Unsupported notification topic")

    # Resale Intelligence does not currently store eBay buyer account profiles,
    # usernames or EIAS tokens. Therefore there is no buyer personal data to erase.
    # Keep only the notification ID/topic/status for a minimal audit trail.
    try:
        _record_notification(notification_id, topic, "acknowledged_no_buyer_data_stored")
    except Exception as exc:
        # Do not acknowledge if the audit record could not be safely persisted:
        # eBay can retry the notification.
        raise HTTPException(status_code=500, detail="Could not record notification") from exc

    return Response(status_code=204)
