"""Manual live eBay API smoke test; run with ``python check_ebay_connection.py``."""

import os
import base64
import json
import urllib.request
import urllib.parse
import urllib.error

from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("EBAY_CLIENT_ID")
CLIENT_SECRET = os.getenv("EBAY_CLIENT_SECRET")

if not CLIENT_ID or not CLIENT_SECRET:
    raise SystemExit(
        "ERROR: eBay credentials missing from .env"
    )

credentials = f"{CLIENT_ID}:{CLIENT_SECRET}"
encoded = base64.b64encode(
    credentials.encode()
).decode()

token_url = (
    "https://api.ebay.com/identity/v1/oauth2/token"
)

headers = {
    "Authorization": f"Basic {encoded}",
    "Content-Type": "application/x-www-form-urlencoded"
}

payload = urllib.parse.urlencode({
    "grant_type": "client_credentials",
    "scope": "https://api.ebay.com/oauth/api_scope"
}).encode()

print("\n1. Testing eBay Production authentication...")

try:
    request = urllib.request.Request(
        token_url,
        data=payload,
        headers=headers,
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        token_data = json.loads(response.read())

    access_token = token_data["access_token"]

    print("SUCCESS: Production authentication working.")

except urllib.error.HTTPError as error:
    print("AUTHENTICATION FAILED:", error.code)
    print(error.read().decode())
    raise SystemExit(1)

except Exception as error:
    print("CONNECTION ERROR:", error)
    raise SystemExit(1)


print("\n2. Testing eBay Browse API...")

search_url = (
    "https://api.ebay.com/buy/browse/v1/"
    "item_summary/search?"
    + urllib.parse.urlencode({
        "q": "DeWalt drill",
        "limit": 3
    })
)

search_headers = {
    "Authorization": f"Bearer {access_token}",
    "X-EBAY-C-MARKETPLACE-ID": "EBAY_GB"
}

try:
    request = urllib.request.Request(
        search_url,
        headers=search_headers
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        results = json.loads(response.read())

    items = results.get("itemSummaries", [])

    print("SUCCESS: Browse API responded.")
    print("Listings returned:", len(items))

    for item in items:
        print(
            item.get("title", "Unknown"),
            "-",
            item.get("price", {}).get("value", "?"),
            item.get("price", {}).get("currency", "")
        )

except urllib.error.HTTPError as error:
    print("BROWSE API ERROR:", error.code)
    print(error.read().decode())

except Exception as error:
    print("CONNECTION ERROR:", error)


print("\nTest completed.")