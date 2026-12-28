"""Test headless cho logic + DB (không cần màn hình/GUI).

Chạy: python -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goseller_mien_phi import logic  # noqa: E402
from goseller_mien_phi.db import Database  # noqa: E402


class LogicTest(unittest.TestCase):
    def test_parse_and_format_money(self):
        self.assertEqual(logic.parse_money("1.250.000"), 1250000)
        self.assertEqual(logic.parse_money("150000"), 150000)
        self.assertEqual(logic.parse_money(""), 0)
        self.assertEqual(logic.format_money(1250000), "1.250.000 đ")

    def test_discount_percent(self):
        self.assertEqual(logic.discount_percent(200000, 150000), 25.0)
        self.assertEqual(logic.discount_percent(0, 100), 0.0)
        self.assertEqual(logic.discount_percent(89000, 79000), 11.2)

    def test_flash_sale_validation(self):
        ok = logic.validate_flash_sale(200000, 150000, 50, 20,
                                       "2026-12-28 20:00",
                                       "2026-12-28 22:00")
        self.assertEqual(ok, [])
        bad_price = logic.validate_flash_sale(100000, 100000, 50, 10)
        self.assertTrue(any("giá gốc" in w for w in bad_price))
        bad_stock = logic.validate_flash_sale(200000, 150000, 10, 30)
        self.assertTrue(any("vượt tồn kho" in w for w in bad_stock))
        bad_time = logic.validate_flash_sale(200000, 150000, 50, 10,
                                             "2026-12-28 22:00",
                                             "2026-12-28 20:00")
        self.assertTrue(any("kết thúc" in w for w in bad_time))

    def test_next_bump_plus_4h(self):
        base = datetime(2026, 12, 28, 21, 30)
        self.assertEqual(logic.next_bump_time(base),
                         base + timedelta(hours=4))
        self.assertTrue(logic.is_due("2026-12-28 20:00",
                                     now=datetime(2026, 12, 28, 21, 0)))
        self.assertFalse(logic.is_due("2026-12-28 20:00",
                                      now=datetime(2026, 12, 28, 21, 0),
                                      status="Bỏ qua"))

    def test_bump_group_max_5(self):
        self.assertEqual(logic.validate_bump_group([1, 2, 3]), [])
        self.assertTrue(logic.validate_bump_group([1, 2, 3, 4, 5, 6]))
        self.assertTrue(logic.validate_bump_group([]))

    def test_fill_template(self):
        text = logic.fill_template(
            "Chào {ten_khach}, đơn {ma_don} tại {ten_shop}. {thieu}",
            ten_khach="An", ma_don="SP1", ten_shop="Shop A")
        self.assertEqual(text, "Chào An, đơn SP1 tại Shop A. {thieu}")

    def test_csv_round_trip(self):
        products = [{
            "ten": "Áo thun, size L", "sku": "AT-L", "gia": 150000,
            "ton_kho": 50, "san": "Shopee", "ten_shop": "Shop A",
            "link": "https://example.com/a", "anh_url": "",
            "trang_thai": "Đang bán", "ghi_chu": "mẫu",
        }]
        rows = logic.products_from_csv(logic.products_to_csv(products))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ten"], "Áo thun, size L")
        self.assertEqual(rows[0]["gia"], 150000)
        self.assertEqual(rows[0]["ton_kho"], 50)

    def test_duplicate_draft(self):
        draft = logic.duplicate_product_draft(
            {"id": 9, "ten": "Áo thun", "sku": "AT", "san": "Shopee",
             "ten_shop": "Shop A", "link": "https://x", "ghi_chu": ""},
            "TikTok Shop", "Shop B")
        self.assertEqual(draft["ten"], "Áo thun [TikTok Shop]")
        self.assertEqual(draft["trang_thai"], "Bản nháp")
        self.assertEqual(draft["link"], "")
        self.assertNotIn("id", draft)

    def test_packing_slips_html_escapes(self):
        html_text = logic.packing_slips_html([{
            "ma_don": "<script>", "san": "Shopee", "ten_shop": "A",
            "ten_khach": "An", "tong_tien": 150000,
            "trang_thai": "Chờ xử lý"}])
        self.assertIn("&lt;script&gt;", html_text)
        self.assertIn("150.000 đ", html_text)


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "data.db")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_crud_shop_product_order(self):
        shop_id = self.db.insert("shops", {
            "san": "Shopee", "ten_shop": "Shop A",
            "trang_thai": "Đang hoạt động"})
        self.assertEqual(self.db.get("shops", shop_id)["ten_shop"], "Shop A")
        self.db.update("shops", shop_id, {"ten_shop": "Shop A2"})
        self.assertEqual(self.db.get("shops", shop_id)["ten_shop"], "Shop A2")

        product_id = self.db.insert("products", {
            "ten": "Áo thun", "sku": "AT", "gia": 150000, "ton_kho": 50,
            "san": "Shopee", "shop_id": shop_id, "ten_shop": "Shop A2",
            "trang_thai": "Đang bán"})
        self.assertEqual(len(self.db.search_products("áo")), 1)
        self.assertEqual(len(self.db.search_products("", "Lazada")), 0)

        draft_id = self.db.duplicate_product(product_id, "Lazada", "Shop L")
        draft = self.db.get("products", draft_id)
        self.assertEqual(draft["san"], "Lazada")
        self.assertEqual(draft["trang_thai"], "Bản nháp")

        self.db.insert("orders", {
            "ma_don": "SP1", "san": "Shopee", "ten_khach": "An",
            "tong_tien": 150000, "trang_thai": "Chờ xử lý"})
        stats = self.db.dashboard()
        self.assertEqual(stats["shops"], 1)
        self.assertEqual(stats["products"], 2)
        self.assertEqual(stats["pending_orders"], 1)

        self.db.delete("products", draft_id)
        self.assertIsNone(self.db.get("products", draft_id))

    def test_bump_reschedule_plus_4h(self):
        product_id = self.db.insert("products", {"ten": "SP", "gia": 1000})
        sched_id = self.db.create_bump_schedule(
            "Nhóm 1", [product_id],
            shop={"ten_shop": "Shop A", "san": "Shopee"},
            next_at=datetime(2026, 12, 28, 20, 0))
        self.assertEqual(len(self.db.due_bumps(
            now=datetime(2026, 12, 28, 21, 0))), 1)
        next_at = self.db.mark_bumped(
            sched_id, now=datetime(2026, 12, 28, 21, 0))
        self.assertEqual(next_at, "2026-12-29 01:00:00")
        self.assertEqual(len(self.db.due_bumps(
            now=datetime(2026, 12, 28, 21, 0))), 0)
        with self.assertRaises(ValueError):
            self.db.create_bump_schedule("Quá 5", [1, 2, 3, 4, 5, 6])

    def test_templates_seeded(self):
        self.assertGreaterEqual(self.db.count("message_templates"), 5)
        self.assertEqual(self.db.count("review_templates"), 5)

    def test_csv_import_export_db(self):
        self.db.insert("products", {
            "ten": "Quần jean", "sku": "QJ", "gia": 320000, "ton_kho": 20,
            "san": "TikTok Shop", "trang_thai": "Đang bán"})
        csv_text = self.db.export_products_csv()
        other = Database(Path(self.tmp.name) / "other.db")
        try:
            self.assertEqual(other.import_products_csv(csv_text), 1)
            self.assertEqual(other.list_all("products")[0]["ten"],
                             "Quần jean")
        finally:
            other.close()

    def test_json_backup_restore(self):
        self.db.seed_sample_data()
        backup = self.db.backup_json()
        data = json.loads(backup)
        self.assertEqual(data["app"], "GoSellerMienPhi")
        other = Database(Path(self.tmp.name) / "restore.db")
        try:
            counts = other.restore_json(backup)
            self.assertEqual(counts["shops"], 1)
            self.assertEqual(counts["products"], 2)
            self.assertEqual(other.count("orders"), 1)
            self.assertEqual(other.count("bump_schedules"), 1)
        finally:
            other.close()

    def test_no_credential_columns(self):
        # v2: proxy host/port được lưu (không mật khẩu proxy);
        # mật khẩu/cookie/token vẫn cấm tuyệt đối.
        banned = ("password", "mat_khau", "cookie", "token")
        for table in ("shops", "products", "orders", "customers"):
            cols = [r[1].lower() for r in self.db.conn.execute(
                f"PRAGMA table_info({table})")]
            for col in cols:
                self.assertFalse(any(b in col for b in banned),
                                 f"{table}.{col}")


if __name__ == "__main__":
    unittest.main()
