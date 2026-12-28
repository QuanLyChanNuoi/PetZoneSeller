"""Test headless cho phạm vi v2 mở rộng (full nhóm chức năng)."""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goseller_mien_phi import logic  # noqa: E402
from goseller_mien_phi.db import Database  # noqa: E402


class V2bLogicTest(unittest.TestCase):
    def test_name_variant_and_version_apply(self):
        self.assertEqual(
            logic.suggest_name_variant("Áo thun [Shopee]", "Lazada", 0),
            "Áo thun [Lazada]")
        applied = logic.apply_product_version(
            {"ten": "Áo", "gia": 100, "ghi_chu": "gốc"},
            {"ten": "Áo bản B", "gia": 90, "mo_ta": "mô tả B",
             "anh_url": "https://x/b.jpg"})
        self.assertEqual(applied["ten"], "Áo bản B")
        self.assertEqual(applied["gia"], 90)
        self.assertIn("mô tả B", applied["ghi_chu"])

    def test_platform_csv_export_import_flexible_headers(self):
        products = [{"ten": "Áo thun", "sku": "AT", "gia": 150000,
                     "ton_kho": 50, "ghi_chu": "cotton",
                     "anh_url": "https://x/a.jpg"}]
        for platform in ("Shopee", "TikTok Shop", "Lazada", "Tiki"):
            text = logic.platform_products_csv(products, platform)
            rows = logic.products_from_platform_csv(text, platform)
            self.assertEqual(len(rows), 1, platform)
            self.assertEqual(rows[0]["ten"], "Áo thun", platform)
            self.assertEqual(rows[0]["gia"], 150000, platform)
            self.assertEqual(rows[0]["san"], platform)
            self.assertEqual(rows[0]["trang_thai"], "Bản nháp")
        # CSV kiểu sàn xuất ra, tiêu đề tiếng Anh khác thứ tự.
        foreign = ("Seller SKU,Product Name,Quantity,Price\n"
                   "QJ,Quần jean,20,320000\n")
        rows = logic.products_from_platform_csv(foreign, "Lazada")
        self.assertEqual(rows[0]["sku"], "QJ")
        self.assertEqual(rows[0]["ton_kho"], 20)

    def test_revenue_report_and_top_products(self):
        orders = [
            {"trang_thai": "Đã giao", "tong_tien": 100000,
             "ngay_dat": "2026-12-27 10:00:00", "ten_shop": "A",
             "san": "Shopee", "san_pham": "Áo"},
            {"trang_thai": "Đang giao", "tong_tien": 50000,
             "ngay_dat": "2026-12-27 11:00:00", "ten_shop": "A",
             "san": "Shopee", "san_pham": "Áo"},
            {"trang_thai": "Đã hủy", "tong_tien": 999000,
             "ngay_dat": "2026-12-28 10:00:00", "ten_shop": "B",
             "san": "Lazada", "san_pham": "Quần"},
            {"trang_thai": "Đã giao", "tong_tien": 200000,
             "ngay_dat": "2026-12-28 10:00:00", "ten_shop": "B",
             "san": "Lazada", "san_pham": "Quần"},
        ]
        by_day = logic.revenue_report(orders, "ngay")
        self.assertEqual(by_day[0]["doanh_thu"], 150000)
        self.assertEqual(by_day[1]["doanh_thu"], 200000)
        by_shop = {r["nhom"]: r for r in logic.revenue_report(orders, "shop")}
        self.assertEqual(by_shop["A"]["so_don"], 2)
        top = logic.top_products(orders)
        self.assertEqual(top[0]["san_pham"], "Áo")
        self.assertIn("Nhóm,Số đơn,Doanh thu", logic.report_csv(by_day))

    def test_inventory_by_sku_flags_mismatch(self):
        groups = logic.inventory_by_sku([
            {"sku": "AT", "ten": "Áo", "ton_kho": 50, "san": "Shopee"},
            {"sku": "AT", "ten": "Áo", "ton_kho": 30, "san": "Lazada"},
            {"sku": "QJ", "ten": "Quần", "ton_kho": 10, "san": "Shopee"},
            {"sku": "", "ten": "Không SKU", "ton_kho": 1},
        ])
        self.assertEqual(len(groups), 2)
        at = [g for g in groups if g["sku"] == "AT"][0]
        self.assertTrue(at["lech"])
        self.assertEqual(at["tong_ton"], 80)

    def test_translate_url(self):
        url = logic.translate_url("你好 世界", source="zh-CN")
        self.assertIn("translate.google.com", url)
        self.assertIn("sl=zh-CN", url)
        self.assertNotIn("你好", url)  # đã mã hóa URL


class V2bDatabaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "data.db")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _shop_product(self):
        shop_id = self.db.insert("shops", {
            "san": "Shopee", "ten_shop": "Shop A",
            "trang_thai": "Đang hoạt động"})
        p1 = self.db.insert("products", {
            "ten": "Áo thun", "sku": "AT", "gia": 150000, "ton_kho": 3,
            "san": "Shopee", "shop_id": shop_id, "ten_shop": "Shop A",
            "trang_thai": "Đang bán"})
        p2 = self.db.insert("products", {
            "ten": "Quần jean", "sku": "QJ", "gia": 320000, "ton_kho": 50,
            "san": "Shopee", "shop_id": shop_id, "ten_shop": "Shop A",
            "trang_thai": "Đang bán"})
        return shop_id, p1, p2

    def test_bulk_duplicate_with_version(self):
        shop_id, p1, p2 = self._shop_product()
        version_id = self.db.insert("product_versions", {
            "product_id": p1, "ten_phien_ban": "Bản Lazada",
            "ten": "Áo thun cotton", "mo_ta": "Mô tả riêng",
            "gia": 145000})
        created = self.db.bulk_duplicate_products(
            [p1, p2], "Lazada", "Shop L", None, version_id=version_id)
        self.assertEqual(len(created), 2)
        drafts = [self.db.get("products", i) for i in created]
        self.assertTrue(all(d["trang_thai"] == "Bản nháp" for d in drafts))
        self.assertTrue(all(d["san"] == "Lazada" for d in drafts))
        self.assertIn("Áo thun cotton", drafts[0]["ten"])
        self.assertEqual(drafts[0]["gia"], 145000)
        self.assertEqual(len(self.db.product_versions_of(p1)), 1)

    def test_clone_flash_sale_week(self):
        _shop, p1, _p2 = self._shop_product()
        flash_id = self.db.insert("flash_sales", {
            "product_id": p1, "ten_san_pham": "Áo thun",
            "gia_goc": 150000, "gia_sale": 99000, "ton_kho_sale": 10,
            "bat_dau": "2026-12-28 20:00:00",
            "ket_thuc": "2026-12-28 22:00:00",
            "trang_thai": "Đã lên lịch"})
        created = self.db.clone_flash_sale_days(flash_id, 7)
        self.assertEqual(len(created), 7)
        last = self.db.get("flash_sales", created[-1])
        self.assertEqual(last["bat_dau"], "2027-01-04 20:00:00")

    def test_task_list_gathers_work(self):
        shop_id, p1, _p2 = self._shop_product()
        self.db.create_bump_schedule(
            "Nhóm 1", [p1],
            shop={"id": shop_id, "ten_shop": "Shop A", "san": "Shopee"},
            next_at=datetime(2026, 12, 28, 20, 0))
        self.db.insert("orders", {
            "ma_don": "SP1", "san": "Shopee", "shop_id": shop_id,
            "ten_shop": "Shop A", "tong_tien": 150000,
            "trang_thai": "Chờ xử lý"})
        tasks = self.db.task_list(now=datetime(2026, 12, 28, 21, 0))
        kinds = {t["loai"] for t in tasks}
        self.assertIn("Đẩy sản phẩm", kinds)
        self.assertIn("Đơn chờ xử lý", kinds)
        self.assertIn("Tồn kho thấp", kinds)  # Áo thun còn 3

    def test_remarketing_filter_and_contact_log(self):
        customer_id = self.db.insert("customers", {
            "ten_khach": "An", "sdt": "0901", "san": "Shopee"})
        self.db.insert("customers", {"ten_khach": "Bình", "sdt": "0902"})
        old = datetime(2026, 11, 1, 10, 0)
        self.db.insert("orders", {
            "ma_don": "SP1", "ten_khach": "An", "sdt": "0901",
            "ten_shop": "Shop A", "tong_tien": 100000,
            "trang_thai": "Đã giao", "ngay_dat": logic.to_iso(old)})
        now = old + timedelta(days=45)
        rows = self.db.remarketing_customers(
            shop_name="Shop A", min_days_since=30, now=now)
        self.assertEqual([r["ten_khach"] for r in rows], ["An"])
        self.assertEqual(rows[0]["so_ngay_tu_lan_mua"], 45)
        self.db.mark_remarketing_contacted(customer_id, "An",
                                           ten_shop="Shop A")
        rows = self.db.remarketing_customers(now=now)
        an = [r for r in rows if r["ten_khach"] == "An"][0]
        self.assertTrue(an["da_lien_he_luc"])

    def test_staff_pin_hash_and_assignment(self):
        shop_id, _p1, _p2 = self._shop_product()
        staff_id = self.db.create_staff(
            "Nhân viên Lan", "Nhân viên", "1234", shop_ids=[shop_id])
        row = self.db.get("staff", staff_id)
        self.assertNotIn("1234", row["pin_hash"])
        self.assertTrue(self.db.verify_staff_pin(staff_id, "1234"))
        self.assertFalse(self.db.verify_staff_pin(staff_id, "9999"))
        self.assertEqual(self.db.staff_shop_ids(staff_id), [shop_id])
        with self.assertRaises(ValueError):
            self.db.create_staff("X", "Quản trị", "1234")

    def test_proxy_columns_migrate_and_store(self):
        shop_id, _p1, _p2 = self._shop_product()
        self.db.update("shops", shop_id, {
            "proxy_host": "127.0.0.1", "proxy_port": 8080,
            "proxy_bat": 1})
        shop = self.db.get("shops", shop_id)
        self.assertEqual(shop["proxy_host"], "127.0.0.1")
        self.assertEqual(shop["proxy_bat"], 1)
        cols = [r[1].lower() for r in self.db.conn.execute(
            "PRAGMA table_info(shops)")]
        self.assertFalse(any("password" in c or "mat_khau" in c
                             for c in cols))

    def test_backup_includes_new_tables(self):
        self._shop_product()
        self.db.insert("promotions", {
            "loai": "Voucher của shop", "ten": "Giảm 10%",
            "ma": "GIAM10", "trang_thai": "Nháp"})
        import json

        data = json.loads(self.db.backup_json())
        for table in ("product_versions", "promotions", "staff",
                      "staff_shops", "remarketing_contacts"):
            self.assertIn(table, data["tables"])


if __name__ == "__main__":
    unittest.main()
