import hmac
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from boundary_ml import api


class LocalRequestsTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)
        self.authorized = TestClient(api.app, headers={
            "Authorization": "Bearer " + api.SESSION.decode()})

    def test_authentication_required_by_default(self):
        self.assertEqual(self.client.post("/analyze", json={}).status_code, 401)
        self.assertEqual(self.client.get("/guardian/status").status_code, 401)
        self.assertEqual(self.client.get("/health").status_code, 200)

    @patch.object(api, "SESSION", b"test-session")
    def test_desktop_session(self):
        nonce = "c" * 64
        info = self.client.get("/health", headers={"X-CareKoala-Challenge": nonce}).json()
        self.assertEqual(info["proof"], hmac.digest(
            api.SESSION, ("health:" + nonce).encode(), "sha256").hex())
        self.assertNotIn("proof", self.client.get("/health").json())
        for authorization in ("", "Bearer different"):
            self.assertEqual(self.client.post("/model/release", headers={
                "Authorization": authorization}).status_code, 401)
        auth = {"Authorization": "Bearer test-session"}
        self.assertEqual(self.client.post("/model/release", headers=auth).status_code, 200)
        self.assertEqual(self.client.post("/analyze/mock", headers=auth, json={
            "conversation_id": "local", "boundaries": [],
            "messages": [{"id": "M1", "speaker": "other", "text": "hello"}],
        }).status_code, 200)

    def test_private_input_is_not_reflected(self):
        response = self.authorized.post("/analyze", json={"messages": ["private example"] * 71})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("private example", response.text)

    @patch.object(api, "BODY_LIMIT", 16)
    def test_limit_applies_to_fixed_and_streamed_requests(self):
        for content in (b"x" * 17, iter([b"x" * 8, b"x" * 9])):
            response = self.authorized.post("/analyze", content=content,
                                        headers={"Content-Type": "application/json"})
            self.assertEqual(response.status_code, 413)

    def test_origin_and_content_type(self):
        for origin in ("null", "https://example.org"):
            self.assertEqual(self.authorized.post("/model/release", headers={
                "Origin": origin}).status_code, 403)
        self.assertEqual(self.authorized.post("/analyze", content="text").status_code, 415)
