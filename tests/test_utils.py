"""Webhook helpers: URL parsing, base64, status interpretation."""

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LIB = os.path.join(_ROOT, "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import esp32cam.utils as utils  # noqa: E402


class TestParseUrl(unittest.TestCase):
    def test_http_simple(self):
        self.assertEqual(utils.parse_url("http://example.com/webhook"),
                         ("http", "example.com", 80, "/webhook"))

    def test_https_default_port(self):
        self.assertEqual(utils.parse_url("https://hooks.example.org"),
                         ("https", "hooks.example.org", 443, "/"))

    def test_explicit_port(self):
        self.assertEqual(
            utils.parse_url("http://example.com:8080/a/b?c=d"),
            ("http", "example.com", 8080, "/a/b?c=d"))

    def test_rejects_garbage(self):
        for bad in ("ftp://example.com", "example.com/webhook",
                    "http://", "http://[::1]/x", "http://example.com:port",
                    "http:///path"):
            self.assertIsNone(utils.parse_url(bad), bad)


if __name__ == "__main__":
    unittest.main()
