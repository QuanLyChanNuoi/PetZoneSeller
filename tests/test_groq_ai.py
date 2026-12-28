"""Test Groq AI + kiểm tra trùng lặp (không mạng, không khóa thật)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goseller_mien_phi import groq_ai, logic  # noqa: E402
from goseller_mien_phi.db import Database  # noqa: E402

FAKE_KEY = "gsk_test_khong_phai_khoa_that_1234567890"


def ok_transport(payload_text):
    def transport(url, headers, body, timeout):
        assert url == groq_ai.GROQ_API_URL
        assert headers["Authorization"] == f"Bearer {FAKE_KEY}"
        request = json.loads(body.decode("utf-8"))
        transport.last_request = request
        payload = {"choices": [{"message": {"content": payload_text}}]}
        return 200, json.dumps(payload).encode("utf-8")
    return transport


class PromptAndParseTest(unittest.TestCase):
    def test_prompt_keeps_facts_and_rules(self):
        messages = groq_ai.build_rewrite_messages(
            {"ten": "Dầu tắm FAY Puppy 800ml", "ghi_chu": "Dịu nhẹ",
             "sku": "FAY800", "san": "Shopee"},
            tone="Thân thiện", shop_name="Shop A", variant_index=1)
        joined = messages[0]["content"] + messages[1]["content"]
        self.assertIn("Giữ nguyên mọi thông số sự thật", joined)
        self.assertIn("Không bịa công dụng", joined)
        self.assertIn("120 ký tự", joined)
        self.assertIn("FAY800", joined)
        self.assertIn("phiên bản số 2", joined)

    def test_parse_rewrite_json_fenced(self):
        result = groq_ai.parse_rewrite_json(
            '```json\n{"title": "T", "description": "D", '
            '"keywords": ["a", "b"]}\n```')
        self.assertEqual(result["title"], "T")
        self.assertEqual(result["keywords"], ["a", "b"])

    def test_parse_rewrite_json_missing_fields(self):
        with self.assertRaises(groq_ai.GroqError):
            groq_ai.parse_rewrite_json('{"title": "chỉ tiêu đề"}')


class GroqCallTest(unittest.TestCase):
    def test_rewrite_product_happy_path(self):
        transport = ok_transport(json.dumps({
            "title": "Sữa tắm FAY cho chó con 800ml dịu nhẹ",
            "description": "Mô tả mới khác biệt.",
            "keywords": ["sữa tắm chó"]}, ensure_ascii=False))
        result = groq_ai.rewrite_product(
            FAKE_KEY, {"ten": "Dầu tắm FAY 800ml", "san": "Shopee"},
            transport=transport)
        self.assertEqual(result["model"], groq_ai.DEFAULT_MODEL)
        self.assertIn("FAY", result["title"])
        self.assertEqual(
            transport.last_request["response_format"],
            {"type": "json_object"})

    def test_model_fallback(self):
        calls = []

        def transport(url, headers, body, timeout):
            model = json.loads(body.decode("utf-8"))["model"]
            calls.append(model)
            if model == groq_ai.DEFAULT_MODEL:
                payload = {"error": {
                    "code": "model_not_found",
                    "message": f"The model {model} does not exist"}}
                return 404, json.dumps(payload).encode("utf-8")
            payload = {"choices": [{"message": {"content": "OK"}}]}
            return 200, json.dumps(payload).encode("utf-8")

        used = groq_ai.test_key(FAKE_KEY, transport=transport)
        self.assertEqual(used, groq_ai.FALLBACK_MODELS[0])
        self.assertEqual(calls, [groq_ai.DEFAULT_MODEL,
                                 groq_ai.FALLBACK_MODELS[0]])

    def test_error_mapping_401_429(self):
        for status, kind in [(401, "auth"), (429, "rate_limit")]:
            def transport(url, headers, body, timeout, status=status):
                payload = {"error": {"message": "x"}}
                return status, json.dumps(payload).encode("utf-8")
            with self.assertRaises(groq_ai.GroqError) as ctx:
                groq_ai.chat_completion(
                    FAKE_KEY, [{"role": "user", "content": "hi"}],
                    transport=transport)
            self.assertEqual(ctx.exception.kind, kind)

    def test_no_key_error(self):
        with self.assertRaises(groq_ai.GroqError) as ctx:
            groq_ai.chat_completion("", [{"role": "user",
                                          "content": "hi"}])
        self.assertEqual(ctx.exception.kind, "auth")

    def test_translate(self):
        transport = ok_transport("Sữa tắm cho chó 800ml")
        result = groq_ai.translate_text(FAKE_KEY, "狗洗发水 800ml",
                                        transport=transport)
        self.assertEqual(result, "Sữa tắm cho chó 800ml")


class KeyStoreTest(unittest.TestCase):
    def test_dpapi_path_with_mocked_protector(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = groq_ai.GroqKeyStore(
                directory=tmp, platform="win32",
                protect=lambda b: b[::-1],
                unprotect=lambda b: b[::-1])
            self.assertTrue(store.encrypted)
            store.save_key(FAKE_KEY)
            raw = store.key_path.read_bytes()
            self.assertTrue(raw.startswith(b"DPAPI1"))
            self.assertNotIn(FAKE_KEY.encode(), raw)
            self.assertEqual(store.load_key(), FAKE_KEY)
            store.delete_key()
            self.assertEqual(store.load_key(), "")

    def test_non_windows_fallback_warns_not_encrypted(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = groq_ai.GroqKeyStore(directory=tmp, platform="linux")
            self.assertFalse(store.encrypted)
            store.save_key(FAKE_KEY)
            self.assertEqual(store.load_key(), FAKE_KEY)
            self.assertNotIn(FAKE_KEY.encode(),
                             store.key_path.read_bytes())

    def test_model_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = groq_ai.GroqKeyStore(directory=tmp, platform="linux")
            self.assertEqual(store.load_model(), groq_ai.DEFAULT_MODEL)
            store.save_model("llama-3.1-8b-instant")
            self.assertEqual(store.load_model(), "llama-3.1-8b-instant")

    def test_key_never_in_backup_or_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = groq_ai.GroqKeyStore(directory=tmp, platform="linux")
            store.save_key(FAKE_KEY)
            db = Database(Path(tmp) / "data.db")
            db.insert("products", {"ten": "SP thử", "gia": 1000})
            self.assertNotIn(FAKE_KEY, db.backup_json())
            self.assertNotIn(FAKE_KEY, db.export_products_csv())
            db.close()


class SimilarityTest(unittest.TestCase):
    def test_identical_is_high_risk(self):
        product = {"id": 1, "ten": "Dầu tắm FAY Puppy 800ml",
                   "ghi_chu": "Dịu nhẹ cho da chó con"}
        others = [{"id": 2, "ten": "Dau tam FAY Puppy 800ml",
                   "ghi_chu": "Diu nhe cho da cho con"}]
        risk = logic.duplicate_risk(product, others)
        self.assertEqual(risk["score"], 1.0)
        self.assertEqual(risk["level"], "cao")
        self.assertEqual(risk["matched_id"], 2)

    def test_different_is_low_risk(self):
        product = {"id": 1, "ten": "Sữa tắm thảo dược cho cún nhỏ",
                   "ghi_chu": "Chiết xuất thiên nhiên, thơm lâu"}
        others = [{"id": 2, "ten": "Thức ăn hạt cho mèo trưởng thành",
                   "ghi_chu": "Giàu đạm, túi 2kg"}]
        risk = logic.duplicate_risk(product, others)
        self.assertEqual(risk["level"], "thấp")

    def test_self_excluded_and_suggestions(self):
        product = {"id": 1, "ten": "A B C", "ghi_chu": "x y z"}
        risk = logic.duplicate_risk(product, [dict(product)])
        self.assertEqual(risk["score"], 0.0)
        self.assertTrue(any("ảnh bìa" in s
                            for s in risk["suggestions"]))


if __name__ == "__main__":
    unittest.main()
