import asyncio
import hashlib
import json
import unittest
from unittest.mock import patch, MagicMock

from fastapi import HTTPException, Request

import ebay_notifications as notifications


class TestEbayNotificationChallenge(unittest.TestCase):

    def setUp(self):
        self.env = patch.dict(
            "os.environ",
            {
                "EBAY_NOTIFICATION_ENDPOINT":
                    "https://example.com/ebay/notifications",
                "EBAY_NOTIFICATION_VERIFICATION_TOKEN":
                    "a" * 64,
            },
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_challenge_response_is_correct(self):
        challenge = "test-challenge"

        expected = hashlib.sha256(
            (
                challenge
                + ("a" * 64)
                + "https://example.com/ebay/notifications"
            ).encode("utf-8")
        ).hexdigest()

        self.assertEqual(
            notifications._challenge_response(challenge),
            expected,
        )

    def test_invalid_short_token_is_rejected(self):
        with patch.dict(
            "os.environ",
            {"EBAY_NOTIFICATION_VERIFICATION_TOKEN": "short"},
        ):
            with self.assertRaises(RuntimeError):
                notifications._get_verification_token()

    def test_http_endpoint_returns_challenge(self):
        response = asyncio.run(
            notifications.ebay_notification_challenge(
                challenge_code="test-challenge"
            )
        )

        self.assertEqual(response.status_code, 200)

        data = json.loads(response.body)
        self.assertIn("challengeResponse", data)
        self.assertEqual(len(data["challengeResponse"]), 64)

    def test_missing_challenge_is_rejected(self):
        with self.assertRaises(HTTPException) as context:
            asyncio.run(
                notifications.ebay_notification_challenge(
                    challenge_code=None
                )
            )

        self.assertEqual(context.exception.status_code, 400)


class TestEbayNotificationProcessing(unittest.TestCase):

    def make_request(self, body):
        async def receive():
            return {
                "type": "http.request",
                "body": body,
                "more_body": False,
            }

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/ebay/notifications",
            "headers": [],
            "query_string": b"",
            "server": ("testserver", 80),
            "client": ("testclient", 12345),
            "scheme": "http",
        }

        return Request(scope, receive)

    def make_payload(self):
        return {
            "metadata": {
                "topic": "MARKETPLACE_ACCOUNT_DELETION"
            },
            "notification": {
                "notificationId": "test-notification-001",
                "data": {}
            }
        }

    def test_invalid_signature_is_rejected(self):
        body = json.dumps(self.make_payload()).encode("utf-8")
        request = self.make_request(body)

        with patch.object(
            notifications,
            "_verify_ebay_signature",
            return_value=False,
        ):
            with self.assertRaises(HTTPException) as context:
                asyncio.run(
                    notifications.receive_ebay_notification(
                        request,
                        x_ebay_signature="invalid",
                    )
                )

        self.assertEqual(context.exception.status_code, 412)

    def test_invalid_json_is_rejected(self):
        request = self.make_request(b"not valid json")

        with patch.object(
            notifications,
            "_verify_ebay_signature",
            return_value=True,
        ):
            with self.assertRaises(HTTPException) as context:
                asyncio.run(
                    notifications.receive_ebay_notification(
                        request,
                        x_ebay_signature="test",
                    )
                )

        self.assertEqual(context.exception.status_code, 400)

    def test_missing_notification_id_is_rejected(self):
        payload = {
            "metadata": {
                "topic": "MARKETPLACE_ACCOUNT_DELETION"
            },
            "notification": {}
        }

        request = self.make_request(
            json.dumps(payload).encode("utf-8")
        )

        with patch.object(
            notifications,
            "_verify_ebay_signature",
            return_value=True,
        ):
            with self.assertRaises(HTTPException) as context:
                asyncio.run(
                    notifications.receive_ebay_notification(
                        request,
                        x_ebay_signature="test",
                    )
                )

        self.assertEqual(context.exception.status_code, 400)

    def test_unsupported_topic_is_rejected(self):
        payload = self.make_payload()
        payload["metadata"]["topic"] = "UNSUPPORTED_TOPIC"

        request = self.make_request(
            json.dumps(payload).encode("utf-8")
        )

        with patch.object(
            notifications,
            "_verify_ebay_signature",
            return_value=True,
        ):
            with self.assertRaises(HTTPException) as context:
                asyncio.run(
                    notifications.receive_ebay_notification(
                        request,
                        x_ebay_signature="test",
                    )
                )

        self.assertEqual(context.exception.status_code, 400)

    def test_valid_notification_is_recorded_and_acknowledged(self):
        payload = self.make_payload()

        request = self.make_request(
            json.dumps(payload).encode("utf-8")
        )

        with patch.object(
            notifications,
            "_verify_ebay_signature",
            return_value=True,
        ), patch.object(
            notifications,
            "_record_notification",
        ) as record:

            response = asyncio.run(
                notifications.receive_ebay_notification(
                    request,
                    x_ebay_signature="test",
                )
            )

        self.assertEqual(response.status_code, 204)

        record.assert_called_once_with(
            "test-notification-001",
            "MARKETPLACE_ACCOUNT_DELETION",
            "acknowledged_no_buyer_data_stored",
        )


class TestEbaySignatureDigestSelection(unittest.TestCase):

    def _signature_header(self, digest):
        metadata = {
            "alg": "ecdsa",
            "digest": digest,
            "kid": "test-key-id",
            "signature": "dGVzdC1zaWduYXR1cmU=",
        }
        return __import__("base64").b64encode(
            json.dumps(metadata).encode("utf-8")
        ).decode("ascii")

    def test_sha1_and_sha256_are_used_as_declared(self):
        from cryptography.hazmat.primitives.asymmetric import ec

        class FakePublicKey:
            def __init__(self):
                self.digest_name = None

            def verify(self, signature, body, verifier):
                self.digest_name = verifier.algorithm.name

        for digest in ("SHA1", "SHA256"):
            with self.subTest(digest=digest):
                fake_key = FakePublicKey()
                with patch.object(
                    notifications, "_fetch_public_key", return_value="test-key"
                ), patch.object(
                    notifications, "_load_public_key", return_value=fake_key
                ):
                    valid = notifications._verify_ebay_signature(
                        b'{"test":true}', self._signature_header(digest)
                    )

                self.assertTrue(valid)
                self.assertEqual(fake_key.digest_name, digest.lower())

    def test_unsupported_digest_is_rejected_before_key_fetch(self):
        with patch.object(
            notifications, "_fetch_public_key"
        ) as fetch_key:
            valid = notifications._verify_ebay_signature(
                b'{"test":true}', self._signature_header("SHA512")
            )

        self.assertFalse(valid)
        fetch_key.assert_not_called()


if __name__ == "__main__":
    unittest.main()