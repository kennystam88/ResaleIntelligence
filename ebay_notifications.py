"""eBay Marketplace Account Deletion notification endpoint."""

from dotenv import load_dotenv
load_dotenv()

import base64
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from database import get_connection

router = APIRouter(tags=["eBay notifications"])

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"

PUBLIC_KEY_URL = (
    "https://api.ebay.com/commerce/notification/v1/public_key/"
)

TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,80}$")


def _required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()

    if not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}"
        )

    return value


def _get_notification_endpoint() -> str:
    endpoint = _required_setting("EBAY_NOTIFICATION_ENDPOINT")

    if not endpoint.startswith("https://"):
        raise RuntimeError(
            "EBAY_NOTIFICATION_ENDPOINT must start with https://"
        )

    return endpoint.rstrip("/")


def _get_verification_token() -> str:
    token = _required_setting(
        "EBAY_NOTIFICATION_VERIFICATION_TOKEN"
    )

    if not TOKEN_PATTERN.fullmatch(token):
        raise RuntimeError(
            "Verification token must be 32–80 characters "
            "using letters, numbers, underscores or hyphens."
        )

    return token


# ---------------------------------------------------------
# ENDPOINT OWNERSHIP CHALLENGE
# ---------------------------------------------------------

def _challenge_response(challenge_code: str) -> str:
    endpoint = _get_notification_endpoint()
    verification_token = _get_verification_token()

    message = (
        challenge_code
        + verification_token
        + endpoint
    ).encode("utf-8")

    return hashlib.sha256(message).hexdigest()


@router.get("/ebay/notifications")
async def ebay_notification_challenge(
    challenge_code: str | None = None
):
    if not challenge_code:
        raise HTTPException(
            status_code=400,
            detail="Missing challenge_code"
        )

    try:
        response_hash = _challenge_response(challenge_code)

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc)
        ) from exc

    return JSONResponse(
        status_code=200,
        content={
            "challengeResponse": response_hash
        }
    )


# ---------------------------------------------------------
# EBAY OAUTH
# ---------------------------------------------------------

def _oauth_access_token() -> str:
    client_id = _required_setting("EBAY_CLIENT_ID")
    client_secret = _required_setting("EBAY_CLIENT_SECRET")

    credentials = base64.b64encode(
        f"{client_id}:{client_secret}".encode("utf-8")
    ).decode("ascii")

    request = urllib.request.Request(
        TOKEN_URL,
        data=urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "scope": "https://api.ebay.com/oauth/api_scope"
        }).encode("ascii"),
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=15
        ) as response:

            token_data = json.loads(
                response.read().decode("utf-8")
            )

    except Exception as exc:
        raise RuntimeError(
            "Could not obtain an eBay OAuth token."
        ) from exc

    access_token = token_data.get("access_token")

    if not access_token:
        raise RuntimeError(
            "eBay OAuth response did not contain an access token."
        )

    return access_token


# ---------------------------------------------------------
# EBAY PUBLIC KEY RETRIEVAL
# ---------------------------------------------------------

@lru_cache(maxsize=16)
def _fetch_public_key(public_key_id: str) -> str:

    access_token = _oauth_access_token()

    url = (
        PUBLIC_KEY_URL
        + urllib.parse.quote(public_key_id, safe="")
    )

    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json"
        },
        method="GET"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=15
        ) as response:

            key_data = json.loads(
                response.read().decode("utf-8")
            )

    except Exception as exc:
        raise RuntimeError(
            "Could not retrieve the eBay notification public key."
        ) from exc

    public_key = key_data.get("key")

    if not public_key or not isinstance(public_key, str):
        raise RuntimeError(
            "eBay public-key response did not contain a usable key."
        )

    return public_key


_last_key_cache_clear = 0.0


# ---------------------------------------------------------
# PUBLIC KEY LOADING
# ---------------------------------------------------------

def _load_public_key(public_key_text: str):

    try:
        from cryptography.hazmat.primitives import serialization

    except ImportError as exc:
        raise RuntimeError(
            "The cryptography package is required."
        ) from exc

    key_text = public_key_text.strip()

    if "BEGIN PUBLIC KEY" not in key_text:

        key_text = (
            "-----BEGIN PUBLIC KEY-----\n"
            + key_text
            + "\n-----END PUBLIC KEY-----"
        )

    try:
        key = serialization.load_pem_public_key(
            key_text.encode("ascii")
        )

    except Exception as exc:
        raise RuntimeError(
            "Could not parse the eBay public key."
        ) from exc

    from cryptography.hazmat.primitives.asymmetric import ec

    if not isinstance(key, ec.EllipticCurvePublicKey):
        raise RuntimeError(
            "The eBay notification public key is not an ECC key."
        )

    return key


# ---------------------------------------------------------
# EBAY SIGNATURE VERIFICATION
# ---------------------------------------------------------

def _verify_ebay_signature(
    raw_body: bytes,
    signature_header: str | None
) -> bool:

    if not signature_header:
        return False

    try:
        # Decode the Base64 signature header.

        decoded_header = base64.b64decode(
            signature_header,
            validate=True
        )

        signature_info = json.loads(
            decoded_header.decode("ascii")
        )

        key_id = signature_info.get("kid")
        signature_b64 = signature_info.get("signature")

        if not key_id or not signature_b64:
            return False

        # Parse the original notification JSON.

        payload = json.loads(
            raw_body.decode("utf-8")
        )

        # Match eBay SDK JSON.stringify(message) behaviour.
        # Compact JSON without additional whitespace.

        message = json.dumps(
            payload,
            separators=(",", ":"),
            ensure_ascii=False
        ).encode("utf-8")

        # Refresh the public-key cache periodically.

        global _last_key_cache_clear

        now = time.monotonic()

        if now - _last_key_cache_clear > 3600:

            _fetch_public_key.cache_clear()

            _last_key_cache_clear = now

        # Retrieve eBay's public key.

        public_key_text = _fetch_public_key(
            str(key_id)
        )

        public_key = _load_public_key(
            public_key_text
        )

        # Decode the actual signature.

        signature = base64.b64decode(
            signature_b64,
            validate=True
        )

        # eBay's official notification SDK uses ssl3-sha1.
        # This corresponds to SHA-1 signature verification.

        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec

        public_key.verify(
            signature,
            message,
            ec.ECDSA(hashes.SHA1())
        )

        return True

    except Exception:
        return False


# ---------------------------------------------------------
# NOTIFICATION DATABASE RECORD
# ---------------------------------------------------------

def _record_notification(
    notification_id: str,
    topic: str,
    status: str
) -> None:

    connection = get_connection()

    try:
        connection.execute(
            """
            INSERT OR IGNORE INTO ebay_notifications
                (
                    notification_id,
                    topic,
                    received_at,
                    processing_status
                )
            VALUES (?, ?, ?, ?)
            """,
            (
                notification_id,
                topic,
                datetime.now(timezone.utc).isoformat(),
                status
            )
        )

        connection.commit()

    finally:
        connection.close()


# ---------------------------------------------------------
# RECEIVE EBAY NOTIFICATIONS
# ---------------------------------------------------------

@router.post("/ebay/notifications")
async def receive_ebay_notification(
    request: Request,
    x_ebay_signature: str | None = Header(
        default=None,
        alias="X-EBAY-SIGNATURE"
    )
):

    raw_body = await request.body()

    # 1. Verify the notification came from eBay.

    if not _verify_ebay_signature(
        raw_body,
        x_ebay_signature
    ):
        raise HTTPException(
            status_code=412,
            detail="Invalid eBay notification signature"
        )

    # 2. Parse notification JSON.

    try:
        payload: dict[str, Any] = json.loads(
            raw_body.decode("utf-8")
        )

    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid JSON notification"
        ) from exc

    # 3. Extract notification information.

    metadata = payload.get("metadata") or {}

    notification = payload.get("notification") or {}

    topic = metadata.get("topic")

    notification_id = notification.get(
        "notificationId"
    )

    if (
        not isinstance(topic, str)
        or not isinstance(notification_id, str)
    ):
        raise HTTPException(
            status_code=400,
            detail="Notification is missing required fields"
        )

    # 4. Only accept Marketplace Account Deletion.

    if topic != "MARKETPLACE_ACCOUNT_DELETION":
        raise HTTPException(
            status_code=400,
            detail="Unsupported notification topic"
        )

    # 5. Record the notification.
    #
    # The current application does not maintain eBay buyer
    # account profiles, usernames or EIAS tokens.
    #
    # This is a minimal audit record, not a substitute for
    # deleting any personal data if such data is introduced
    # into the application in the future.

    try:
        _record_notification(
            notification_id,
            topic,
            "acknowledged_no_buyer_data_stored"
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not record notification"
        ) from exc

    # 6. Acknowledge successful processing.

    return Response(status_code=204)