"""Test v2.1: AI/quy tắc đẩy SP, Flash Sale, bài đăng, nhập link,
việc hôm nay, ảnh của mình, tìm nguồn web. Không mạng, không khóa thật."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from goseller_mien_phi import ai_assist, groq_ai, image_tools, logic  # noqa: E402
from goseller_mien_phi.db import Database  # noqa: E402

NOW = datetime(2026, 12, 28, 9, 10)


def product(pid, **kw):
    base = {"id": pid, "ten": f"Sản phẩm {pid}", "sku": f"SKU{pid}",
            "gia": 200000, "gia_von": 100000, "ton_kho": 60,
            "san": "Shopee", "ten_shop": "Shop A", "shop_id": 1,
            "trang_thai": "Đang bán", "ghi_chu": "Mô tả gốc",
            "nganh_hang": ""}
    base.update(kw)
    return base


def fake_transport(payload_text):
    def transport(url, headers, body, timeout):
        assert "api.groq.com" in url
        payload = {"choices": [{"message": {"content": payload_text}}]}
        return 200, json.dumps(payload).encode()
    return transport


class BumpRuleTest(unittest.TestCase):
    def test_groups_max5_and_spacing_4h(self):
        products = [product(i) for i in range(1, 14)]
        result = ai_assist.propose_bump_groups(products, [], [], now=NOW)
        self.assertEqual(result["source"], ai_assist.SOURCE_RULE)
        self.assertTrue(all(len(g["product_ids"]) <= 5
                            for g in result["groups"]))
        times = [logic.parse_datetime(g["next_at"])
                 for g in result["groups"]]
        for earlier, later in zip(times, times[1:]):
            self.assertGreaterEqual((later - earlier).total_seconds(),
                                    4 * 3600)

    def test_sales_velocity_and_recent_bump_penalty(self):
        products = [product(1, ten="Hạt mèo"), product(2, ten="Pate mèo")]
        orders = [{"san_pham": "Hạt mèo", "trang_thai": "Đã giao",
                   "ngay_dat": "2026-12-27", "tong_tien": 100000}
                  for _ in range(10)]
        schedules = [{"product_ids": "[1]",
                      "last_at": logic.to_iso(NOW - timedelta(hours=1))}]
        scored = ai_assist.score_bump_products(products, orders, schedules,
                                               NOW)
        by_id = {s["product_id"]: s for s in scored}
        self.assertEqual(by_id[1]["orders_30d"], 10)
        self.assertTrue(any("chưa đủ 4 giờ" in r
                            for r in by_id[1]["reasons"]))

    def test_groq_rerank_validates_ids(self):
        products = [product(i) for i in range(1, 8)]
        base = ai_assist.propose_bump_groups(products, [], [], now=NOW)
        text = json.dumps({"groups": [
            {"product_ids": [7, 6, 999, 7], "reason": "ưu tiên"},
            {"product_ids": [1, 2, 3, 4, 5, 6], "reason": "nhóm 2"}],
            "explanation": "tóm tắt"})
        result = ai_assist.groq_rerank_bump(
            "key", base, transport=fake_transport(text))
        self.assertEqual(result["source"], ai_assist.SOURCE_AI)
        self.assertEqual(result["groups"][0]["product_ids"], [7, 6])
        self.assertLessEqual(len(result["groups"][1]["product_ids"]), 5)


class FlashRuleTest(unittest.TestCase):
    def test_margin_floor_and_stock_cap(self):
        items = [{"id": 1, "product_id": 1, "ten_san_pham": "X",
                  "gia_goc": 100000, "gia_von": 80000, "so_luong": 10,
                  "phan_tram_giam": 50, "gioi_han_dat": 0,
                  "gia_sale": 50000}]
        products = {1: product(1, gia=100000, gia_von=80000, ton_kho=40)}
        result = ai_assist.suggest_flash_items(items, products, [])
        sugg = result["suggestions"][0]
        self.assertGreaterEqual(sugg["new"]["gia_sale"], 80000 * 1.05 - 100)
        self.assertLessEqual(sugg["new"]["so_luong"], 20)  # 50% tồn kho
        self.assertGreaterEqual(sugg["new"]["gioi_han_dat"], 1)

    def test_never_below_cost_even_if_floor_low(self):
        items = [{"id": 1, "product_id": 1, "ten_san_pham": "X",
                  "gia_goc": 100000, "gia_von": 95000, "so_luong": 5}]
        products = {1: product(1, gia=100000, gia_von=95000, ton_kho=10)}
        sugg = ai_assist.suggest_flash_items(
            items, products, [], margin_floor=0.5)["suggestions"][0]
        self.assertGreaterEqual(sugg["new"]["gia_sale"], 95000)

    def test_groq_flash_clamped(self):
        items = [{"id": 1, "product_id": 1, "ten_san_pham": "X",
                  "gia_goc": 100000, "gia_von": 80000, "so_luong": 10}]
        products = {1: product(1, gia=100000, gia_von=80000, ton_kho=30)}
        base = ai_assist.suggest_flash_items(items, products, [])
        text = json.dumps({"items": [{"item_id": 1, "phan_tram_giam": 90,
                                      "so_luong": 999,
                                      "gioi_han_dat": 999,
                                      "reason": "AI"}]})
        result = ai_assist.groq_adjust_flash(
            "key", base, transport=fake_transport(text))
        new = result["suggestions"][0]["new"]
        self.assertGreaterEqual(new["gia_sale"], 80000)
        self.assertLessEqual(new["so_luong"], 30)
        self.assertLessEqual(new["gioi_han_dat"], new["so_luong"])


class ListingTest(unittest.TestCase):
    def test_rule_draft_and_paste_order(self):
        draft = ai_assist.build_listing_draft(
            product(1, ten="Hạt cho mèo 1kg", gia_von=100000),
            notes="Giàu đạm; cho mèo trưởng thành", platform="Shopee")
        self.assertEqual(draft["source"], ai_assist.SOURCE_RULE)
        self.assertLessEqual(len(draft["title"]),
                             groq_ai.TITLE_LIMITS["Shopee"])
        self.assertEqual(draft["category"], "Thú cưng")
        self.assertEqual(draft["gia"], 130000)
        labels = [label for label, _ in ai_assist.paste_fields(draft)]
        self.assertTrue(labels[0].startswith("1. Tiêu đề"))
        self.assertTrue(labels[5].startswith("6. Thuộc tính"))

    def test_groq_listing_mocked(self):
        text = json.dumps({
            "title": "Hạt mèo giàu đạm 1kg",
            "description": "Mô tả AI", "keywords": ["hạt mèo"],
            "category": "Thú cưng", "attributes": ["Khối lượng"],
            "image_checklist": ["Ảnh bìa"]}, ensure_ascii=False)
        draft = ai_assist.groq_listing_draft(
            "key", product(1), transport=fake_transport(text))
        self.assertEqual(draft["source"], ai_assist.SOURCE_AI)
        self.assertEqual(draft["title"], "Hạt mèo giàu đạm 1kg")


class StructureLinkTest(unittest.TestCase):
    def test_structure_pasted_text_no_verbatim_long(self):
        long_text = " ".join(["nội dung dài của người khác"] * 40)
        result = ai_assist.structure_product_text(
            {"san": "Shopee", "ten_goi_y": "Áo thun", "item_code": "123"},
            "Áo thun cotton\nChất liệu: Cotton\nGiá: 150.000\n"
            "Tồn kho: 20\n" + long_text)
        self.assertEqual(result["gia"], 150000)
        self.assertEqual(result["ton_kho"], 20)
        self.assertEqual(result["thuoc_tinh"]["Chất liệu"], "Cotton")
        self.assertNotIn(long_text, result["mo_ta"])
        self.assertTrue(any("không chép nguyên văn" in w
                            for w in result["warnings"]))

    def test_foreign_flag_and_missing(self):
        result = ai_assist.structure_product_text(
            {}, "纯棉T恤\n材质：棉\n价格：50")
        self.assertEqual(result["foreign"], "Trung")
        self.assertTrue(any("Bản dịch" in m for m in result["missing"]))

    def test_groq_structure_mocked(self):
        text = json.dumps({
            "ten": "Áo thun cotton", "nganh_hang": "Thời trang",
            "mo_ta": "Mô tả viết lại", "thuoc_tinh": {"Chất liệu": "Cotton"},
            "gia": 0, "ton_kho": 0, "missing": ["Giá bán"]},
            ensure_ascii=False)
        result = ai_assist.groq_structure_product(
            "key", {}, "纯棉T恤", transport=fake_transport(text))
        self.assertEqual(result["source"], ai_assist.SOURCE_AI)
        self.assertEqual(result["ten"], "Áo thun cotton")
        self.assertFalse(any("Bản dịch" in m for m in result["missing"]))


class TaskRankTest(unittest.TestCase):
    def test_ranking_and_actions(self):
        tasks = [
            {"loai": "Tồn kho thấp", "noi_dung": "còn 2", "han": ""},
            {"loai": "Đơn chờ xử lý", "noi_dung": "3 đơn", "han": ""},
            {"loai": "Đẩy sản phẩm", "noi_dung": "tới hạn",
             "han": logic.to_iso(NOW - timedelta(hours=1))},
        ]
        ranked = ai_assist.rank_tasks(tasks, NOW)
        self.assertEqual(ranked["tasks"][0]["loai"], "Đơn chờ xử lý")
        self.assertTrue(all(t["action"] and t["tab"]
                            for t in ranked["tasks"]))

    def test_groq_tasks_mocked(self):
        tasks = [{"loai": "Đơn chờ xử lý", "noi_dung": "3 đơn", "han": ""}]
        text = json.dumps({"summary": "Ưu tiên đơn chờ.",
                           "items": [{"index": 0,
                                      "action": "Đóng gói ngay."}]},
                          ensure_ascii=False)
        result = ai_assist.groq_prioritize_tasks(
            "key", tasks, NOW, transport=fake_transport(text))
        self.assertEqual(result["source"], ai_assist.SOURCE_AI)
        self.assertEqual(result["tasks"][0]["action"], "Đóng gói ngay.")


class OwnImageTest(unittest.TestCase):
    def _synthetic(self):
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (400, 300), (240, 240, 240))
        draw = ImageDraw.Draw(img)
        draw.ellipse([120, 70, 280, 230], fill=(200, 30, 30))
        return img

    def test_remove_background_alpha(self):
        cut = image_tools.remove_background(self._synthetic(),
                                            tolerance=32, feather=0)
        self.assertEqual(cut.mode, "RGBA")
        self.assertEqual(cut.getpixel((5, 5))[3], 0)       # góc = nền
        self.assertEqual(cut.getpixel((200, 150))[3], 255)  # vật thể

    def test_remove_background_keeps_existing_alpha(self):
        from PIL import Image

        img = Image.new("RGBA", (50, 50), (10, 20, 30, 0))
        cut = image_tools.remove_background(img)
        self.assertEqual(cut.getpixel((25, 25))[3], 0)

    def test_tolerance_controls(self):
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (200, 200), (240, 240, 240))
        draw = ImageDraw.Draw(img)
        draw.rectangle([60, 60, 140, 140], fill=(225, 225, 225))
        strict = image_tools.remove_background(img, tolerance=5, feather=0)
        loose = image_tools.remove_background(img, tolerance=40, feather=0)
        self.assertEqual(strict.getpixel((100, 100))[3], 255)
        self.assertEqual(loose.getpixel((100, 100))[3], 0)

    def test_compose_square_and_corner_color(self):
        result = image_tools.compose_product_image(
            self._synthetic(), size=(512, 512), bg_kind="Màu đơn",
            bg_color=(255, 247, 237), tolerance=32, feather=2,
            label_text="Shop A", frame_thickness=0)
        self.assertEqual(result.size, (512, 512))
        corner = result.getpixel((4, 4))
        self.assertGreater(corner[0], 240)
        center = result.getpixel((256, 256))
        self.assertGreater(center[0], center[1] + 40)  # vật thể đỏ

    def test_gradient_and_prepare_pad(self):
        bg = image_tools.make_background((100, 100), "Gradient",
                                         (255, 0, 0), (0, 0, 255))
        self.assertNotEqual(bg.getpixel((0, 0)), bg.getpixel((0, 99)))
        prepared = image_tools.prepare_product_image(
            self._synthetic(), size=(300, 300), mode="pad")
        self.assertEqual(prepared.size, (300, 300))

    def test_export_batch_multiple_sizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "sp.png"
            self._synthetic().save(src)
            outputs, errors = image_tools.export_product_images(
                [str(src)], str(Path(tmp) / "out"),
                platforms=("Shopee", "Lazada"), compose=True, fmt="jpg",
                bg_kind="Trắng")
            self.assertEqual(errors, [])
            self.assertEqual(len(outputs), 2)
            from PIL import Image
            sizes = sorted(Image.open(o).size for o in outputs)
            self.assertEqual(sizes, [(1000, 1000), (1024, 1024)])

    def test_image_source_checklist_and_plan(self):
        self.assertTrue(ai_assist.validate_image_source("Ảnh tự chụp",
                                                        False))
        self.assertEqual(ai_assist.validate_image_source(
            "Nhà cung cấp cho phép dùng", True), [])
        plan = ai_assist.suggest_image_plan(product(1), image_count=2)
        self.assertEqual(plan[0]["vai_tro"], "Ảnh bìa")
        prompt = ai_assist.image_generation_prompt(product(1))
        self.assertIn("no logo", prompt["prompt"])
        self.assertIn("đúng sản phẩm thật", prompt["warning"])
        self.assertIn("không được dùng/tách/ghép", ai_assist.PHOTO_GUIDE)
        request = ai_assist.supplier_image_request("Shop A", "Hạt mèo")
        self.assertIn("Shop A", request)
        self.assertIn("quyền", request)
        record = ai_assist.image_source_record(
            "Nhà cung cấp cho phép dùng", "2026-12-28")
        self.assertIn("2026-12-28", record)

    def test_groq_image_plan_mocked(self):
        text = json.dumps({
            "background": {"color": "#fff7ed", "style": "pastel ấm"},
            "shots": [{"vai_tro": "Ảnh bìa", "mo_ta": "toàn cảnh",
                       "chu_tren_anh": "Chính hãng"}],
            "prompt": "product photo, no logo"}, ensure_ascii=False)
        result = ai_assist.groq_image_plan(
            "key", product(1), transport=fake_transport(text))
        self.assertEqual(result["source"], ai_assist.SOURCE_AI)
        self.assertEqual(result["background"]["color"], "#fff7ed")


class WebSourceTest(unittest.TestCase):
    def test_queries_encoded_vietnamese(self):
        queries = ai_assist.build_web_search_queries(
            "Hạt cho mèo", "Thương hiệu X", "SKU123")
        self.assertEqual(len(queries), 5)
        for query in queries:
            self.assertTrue(query["url"].startswith(
                "https://www.google.com/search?q="))
            self.assertNotIn(" ", query["url"])
        self.assertIn("H%E1%BA%A1t", queries[0]["url"])

    def test_save_read_source_and_rights(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "data.db")
            pid = db.insert("products", {"ten": "Hạt mèo"})
            db.update("products", pid, {
                "nguon_web": "https://example.com/catalogue",
                "trang_thai_quyen_anh": "Đã được cấp quyền",
                "nguon_anh": ai_assist.image_source_record(
                    "Nhà cung cấp cho phép dùng", "2026-12-28")})
            row = db.get("products", pid)
            self.assertEqual(row["nguon_web"],
                             "https://example.com/catalogue")
            self.assertEqual(row["trang_thai_quyen_anh"],
                             "Đã được cấp quyền")
            self.assertIn("2026-12-28", row["nguon_anh"])
            backup = db.backup_dict()
            self.assertEqual(
                backup["tables"]["products"][0]["nguon_web"],
                "https://example.com/catalogue")
            db.close()


if __name__ == "__main__":
    unittest.main()
