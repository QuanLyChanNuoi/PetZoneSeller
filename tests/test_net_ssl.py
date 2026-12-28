"""Test hotfix v2.2.1: SSL certifi + thông báo lỗi thân thiện.

Không gọi mạng thật, không khóa thật.
"""
import json
import ssl
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goseller_mien_phi import groq_ai, net_ssl, update_check  # noqa: E402


def ssl_url_error():
    return urllib.error.URLError(ssl.SSLCertVerificationError(
        1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify "
           "failed: certificate has expired (_ssl.c:1010)"))


class SslContextTest(unittest.TestCase):
    def test_context_uses_certifi_cafile(self):
        sentinel = object()
        with mock.patch.object(net_ssl, "certifi_cafile",
                               return_value="/fake/cacert.pem"), \
                mock.patch.object(net_ssl.ssl, "create_default_context",
                                  return_value=sentinel) as create:
            self.assertIs(net_ssl.ssl_context(), sentinel)
        create.assert_called_once_with(cafile="/fake/cacert.pem")

    def test_context_fallback_without_certifi(self):
        sentinel = object()
        with mock.patch.object(net_ssl, "certifi_cafile",
                               return_value=None), \
                mock.patch.object(net_ssl.ssl, "create_default_context",
                                  return_value=sentinel) as create:
            self.assertIs(net_ssl.ssl_context(), sentinel)
        create.assert_called_once_with()

    def test_certifi_missing_returns_none(self):
        with mock.patch.dict(sys.modules, {"certifi": None}):
            self.assertIsNone(net_ssl.certifi_cafile())

    def test_real_context_verifies(self):
        ctx = net_ssl.ssl_context()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)


class FriendlyErrorTest(unittest.TestCase):
    def test_ssl_error_detected_through_urlerror(self):
        self.assertTrue(net_ssl.is_ssl_error(ssl_url_error()))
        self.assertFalse(net_ssl.is_ssl_error(OSError("offline")))

    def test_ssl_message_friendly_no_raw_repr(self):
        msg = net_ssl.friendly_network_error(ssl_url_error(), "GitHub")
        self.assertIn("ngày/giờ hệ thống", msg)
        self.assertIn("diệt virus/tường lửa", msg)
        self.assertIn("HTTPS", msg)
        self.assertNotIn("urlopen", msg)
        self.assertNotIn("CERTIFICATE_VERIFY_FAILED", msg)
        self.assertNotIn("_ssl.c", msg)

    def test_generic_message(self):
        msg = net_ssl.friendly_network_error(OSError("offline"), "GitHub")
        self.assertIn("offline", msg)
        self.assertNotIn("chứng chỉ", msg)


class HttpsCallSitesTest(unittest.TestCase):
    def test_update_check_passes_ssl_context(self):
        payload = {"tag_name": "v2.2.1", "assets": []}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        sentinel = object()
        with mock.patch.object(net_ssl, "ssl_context",
                               return_value=sentinel), \
                mock.patch.object(urllib.request, "urlopen",
                                  return_value=FakeResponse()) as urlopen:
            info = update_check.fetch_latest_release("2.2.0")
        self.assertTrue(info["is_newer"])
        self.assertIs(urlopen.call_args.kwargs["context"], sentinel)

    def test_groq_transport_ssl_error_friendly(self):
        sentinel = object()
        with mock.patch.object(net_ssl, "ssl_context",
                               return_value=sentinel), \
                mock.patch.object(urllib.request, "urlopen",
                                  side_effect=ssl_url_error()) as urlopen:
            with self.assertRaises(groq_ai.GroqError) as caught:
                groq_ai._default_transport(
                    groq_ai.GROQ_API_URL, {}, b"{}", 5.0)
        self.assertIs(urlopen.call_args.kwargs["context"], sentinel)
        self.assertEqual(caught.exception.kind, "ssl")
        self.assertIn("ngày/giờ hệ thống", str(caught.exception))
        self.assertNotIn("CERTIFICATE_VERIFY_FAILED",
                         str(caught.exception))


if __name__ == "__main__":
    unittest.main()
