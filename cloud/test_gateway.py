"""Offline tests. All photos are generated, all provider exchanges are simulated."""
import base64
import io
import json
import os
import unittest
from unittest.mock import patch

from PIL import Image

import app as gateway
import vision


class GatewayTests(unittest.TestCase):
    def setUp(self):
        token = "a" * 64
        env = patch.dict(os.environ, {"INK2EXCEL_TOKEN": token, "OPENAI_API_KEY": "test-openai",
                                      "GEMINI_API_KEY": "test-gemini"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        gateway.calls.clear()
        self.client = gateway.app.test_client()
        self.headers = {"Authorization": "Bearer " + token}
        stream = io.BytesIO()
        Image.new("RGB", (480, 240), "white").save(stream, "JPEG", exif=b"Exif\0\0PRIVATE")
        self.jpeg = stream.getvalue()
        self.sheet = {"rows": [["Code", "Amount"], ["007", "-12.75"], ["Total", "-12.75"]],
                      "uncertain": ["A2"]}
        mock = patch("vision.requests.post")
        self.post = mock.start()
        self.addCleanup(mock.stop)
        self.response = self.post.return_value.__enter__.return_value
        self.response.status_code = 200

    def scan(self, route="openai/table", image=None):
        return self.client.post("/v1/scan/" + route, data=self.jpeg if image is None else image,
                                headers=self.headers, content_type="image/jpeg")

    def reply(self, data):
        self.response.iter_content.return_value = [json.dumps(data).encode()]

    def test_private_routes_fail_closed(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/v1/providers").status_code, 401)
        self.assertEqual(self.client.post("/v1/scan/openai/table", data=self.jpeg).status_code, 401)
        os.environ["INK2EXCEL_TOKEN"] = ""
        self.assertEqual(self.scan().status_code, 503)
        self.post.assert_not_called()

    def test_only_enabled_providers_are_offered(self):
        self.assertEqual(self.client.get("/v1/providers", headers=self.headers).json["providers"],
                         ["openai", "gemini"])
        del os.environ["OPENAI_API_KEY"]
        self.assertEqual(self.client.get("/v1/providers", headers=self.headers).json["providers"], ["gemini"])
        self.assertEqual(self.scan().status_code, 400)
        self.post.assert_not_called()

    def test_openai_table_and_metadata(self):
        self.reply({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(self.sheet)}}]})
        output = self.scan()
        self.assertEqual(output.json, self.sheet)
        self.assertEqual(output.headers["Cache-Control"], "no-store")
        url, kwargs = self.post.call_args
        self.assertTrue(url[0].startswith("https://api.openai.com/"))
        self.assertFalse(kwargs["allow_redirects"])
        self.assertFalse(kwargs["json"]["store"])
        self.assertTrue(kwargs["json"]["response_format"]["json_schema"]["strict"])
        sent = kwargs["json"]["messages"][0]["content"][1]["image_url"]["url"]
        self.assertNotIn(b"PRIVATE", base64.b64decode(sent.split(",")[1]))

    def test_gemini_notes(self):
        data = {"rows": [["Line 1"], ["=2+2"]], "uncertain": []}
        self.reply({"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps(data)}]}}]})
        self.assertEqual(self.scan("gemini/notes").json, data)
        url, kwargs = self.post.call_args
        self.assertTrue(url[0].startswith("https://generativelanguage.googleapis.com/"))
        self.assertNotIn("test-gemini", url[0])
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "test-gemini")

    def test_reject_bad_images_before_provider(self):
        self.assertEqual(self.scan(image=b"invalid").status_code, 400)
        self.assertEqual(self.scan(image=b"x" * (4*1024*1024 + 1)).status_code, 413)
        stream = io.BytesIO()
        Image.new("L", (2001, 50)).save(stream, "JPEG")
        self.assertEqual(self.scan(image=stream.getvalue()).status_code, 400)
        self.post.assert_not_called()

    def test_invalid_grid(self):
        for rows in ([], [[""]], [["x"], []], [["x"*501]], [["y"]]*601,
                     [[False]], [["a\0b"]], [[None]], [["1","2"]]*301):
            with self.assertRaises(ValueError):
                vision.validate({"rows": rows, "uncertain": []}, "table")
        with self.assertRaises(ValueError):
            vision.validate(self.sheet, "notes")
        with self.assertRaises(ValueError):
            vision.validate(dict(self.sheet, uncertain=["C9"]), "table")

    def test_error_details_are_private_and_no_provider_failover(self):
        self.post.side_effect = RuntimeError("secret and private document")
        error = self.scan("gemini/table")
        self.assertEqual(error.status_code, 502)
        self.assertNotIn(b"private", error.data)
        self.post.assert_called_once()

    def test_rate_limit_counts_failures_and_stops_retries(self):
        with patch.object(gateway, "limit", 1):
            self.response.status_code = 307
            self.assertEqual(self.scan().status_code, 502)
            self.assertEqual(self.scan().status_code, 429)
            self.post.assert_called_once()

    def test_reject_incomplete_outputs(self):
        self.reply({"choices": [{"finish_reason": "length", "message": {"content": json.dumps(self.sheet)}}]})
        self.assertEqual(self.scan().status_code, 502)
        self.reply({"candidates": [{"finishReason": "MAX_TOKENS"}]})
        self.assertEqual(self.scan("gemini/table").status_code, 502)
